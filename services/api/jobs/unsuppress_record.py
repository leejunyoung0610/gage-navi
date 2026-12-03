"""잘못 숨긴 기록 되돌리기 (T-115, docs/runbooks/corrections.md 5-1절). 사람이 직접 실행한다.

    python -m jobs.unsuppress_record <record_id> --reason "<사유>"

정정 요청 숨김(`store.resolve`의 `suppress_record`)의 짝인 `store.unsuppress`를 한 트랜잭션으로
실행한 뒤(숨김 삭제 → 필지 요약 재계산 → 정정 요청 메모 덧붙이기 → 웹 재생성 대기), 커밋 뒤에
웹 재생성을 한 번 부른다. 실패하면 매일 `jobs.correction_maintenance`가 다시 부른다.

출력에는 기록 id·정정 요청 id·재생성 결과만 쓴다(요청 본문은 읽지 않는다).
"""

import argparse
import asyncio
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncEngine

from app.admin.revalidate import revalidate
from app.core.db import get_engine
from app.location.corrections import store
from app.location.corrections.store import UnsuppressProblem

SEOUL = ZoneInfo("Asia/Seoul")


@dataclass(frozen=True)
class UnsuppressResult:
    record_id: int
    requests_noted: list[int]
    paths: list[str]
    revalidated: bool


async def unsuppress_record(
    engine: AsyncEngine, record_id: int, reason: str, today: date
) -> UnsuppressResult | UnsuppressProblem:
    async with engine.begin() as conn:
        result = await store.unsuppress(conn, record_id, reason, today)
    if isinstance(result, UnsuppressProblem):
        return result
    revalidated = False
    if result.paths:
        # 커밋 뒤에 부른다. 정정 요청이 없으면 id 자리에 0 (로그용)
        log_id = result.requests_noted[0] if result.requests_noted else 0
        revalidated = await revalidate(result.paths, log_id)
        if revalidated:
            async with engine.begin() as conn:
                for correction_id in result.requests_noted:
                    await store.mark_revalidated(conn, correction_id, datetime.now(UTC))
    return UnsuppressResult(result.record_id, result.requests_noted, result.paths, revalidated)


def _reason(value: str) -> str:
    if not value.strip():
        raise argparse.ArgumentTypeError("사유가 비었어요")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="jobs.unsuppress_record", description="잘못 숨긴 기록 되돌리기(정정 요청 숨김 해제)"
    )
    parser.add_argument("record_id", type=int, help="숨김을 풀 license_record.id")
    parser.add_argument(
        "--reason", type=_reason, required=True, help="해제 사유(정정 요청 메모에 남는다)"
    )
    args = parser.parse_args(argv)
    today = datetime.now(SEOUL).date()

    async def run() -> UnsuppressResult | UnsuppressProblem:
        engine = get_engine()
        try:
            return await unsuppress_record(engine, args.record_id, args.reason, today)
        finally:
            await engine.dispose()

    result = asyncio.run(run())
    if isinstance(result, UnsuppressProblem):
        print(
            json.dumps(
                {"job": "unsuppress_record", "record_id": args.record_id, "error": result.value},
                ensure_ascii=False,
            )
        )
        return 1
    print(
        json.dumps(
            {
                "job": "unsuppress_record",
                "record_id": result.record_id,
                "requests_noted": result.requests_noted,
                "revalidated": result.revalidated,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
