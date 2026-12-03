"""정정 요청 정리 (docs/30 §3, docs/60 §5, T-023). 매일 1회 (docs/03 §5).

    python -m jobs.correction_maintenance

1. 처리 후 1년이 지난 요청의 `message`를 지운다(행과 처리 결과는 남긴다)
2. 숨김 처리했지만 웹 재생성이 아직 성공하지 않은 요청에 재생성을 다시 요청한다
3. 열린 요청 수와 가장 오래된 열린 요청의 경과 일수(24시간 단위 내림)를 센다 — 처리 기한
   "접수 후 7일 이내(목표)"(docs/60 §3)를 지키려고 새 요청을 알아차리는 신호(T-115,
   docs/runbooks/corrections.md). 열린 요청이 있어도 잡 실패가 아니다(종료 코드는 재생성만 본다)

출력에는 건수·일수만 쓴다(메시지 내용·필지·요청 id는 쓰지 않는다).
"""

import argparse
import asyncio
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncEngine

from app.admin.revalidate import revalidate
from app.core.db import get_engine
from app.location.corrections import store

logger = logging.getLogger(__name__)

# 가장 오래된 열린 요청이 접수 뒤 이 일수 이상이면 ERROR → 오류 보고 메일 경보
# (2026-12-03 사용자 결정, T-115 — 처리 기한 7일 목표의 안전망, docs/runbooks/corrections.md 6절)
OVERDUE_ALERT_DAYS = 3


@dataclass(frozen=True)
class MaintenanceResult:
    messages_purged: int
    revalidation_pending: int
    revalidated: int
    open_requests: int
    oldest_open_age_days: int | None  # 열린 요청이 없으면 None


async def maintain(engine: AsyncEngine, now: datetime) -> MaintenanceResult:
    async with engine.begin() as conn:
        purged = await store.purge_messages(conn, now)
        pending = await store.pending_revalidations(conn)
        open_requests, oldest_age = await store.open_backlog(conn, now)
    done = 0
    for correction_id, paths in pending:
        if await revalidate(paths, correction_id):
            async with engine.begin() as conn:
                await store.mark_revalidated(conn, correction_id, datetime.now(UTC))
            done += 1
    return MaintenanceResult(purged, len(pending), done, open_requests, oldest_age)


def alert_if_overdue(result: MaintenanceResult) -> bool:
    """밀린 정정 요청이 있으면 ERROR 로그(→ Sentry). 수와 일수만 쓴다 — 본문·필지·id 없음."""
    age = result.oldest_open_age_days
    if age is None or age < OVERDUE_ALERT_DAYS:
        return False
    logger.error("correction requests overdue: open=%d oldest_days=%d", result.open_requests, age)
    return True


async def run() -> MaintenanceResult:
    engine = get_engine()
    try:
        return await maintain(engine, datetime.now(UTC))
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(
        prog="jobs.correction_maintenance",
        description="정정 요청 메시지 삭제(처리 후 1년)·웹 재생성 재시도·열린 요청 집계",
    ).parse_args(argv)
    result = asyncio.run(run())
    alert_if_overdue(result)
    print(
        json.dumps(
            {
                "job": "correction_maintenance",
                "messages_purged": result.messages_purged,
                "revalidation_pending": result.revalidation_pending,
                "revalidated": result.revalidated,
                "open_requests": result.open_requests,
                "oldest_open_age_days": result.oldest_open_age_days,
            },
            ensure_ascii=False,
        )
    )
    return 0 if result.revalidated == result.revalidation_pending else 1


if __name__ == "__main__":
    raise SystemExit(main())
