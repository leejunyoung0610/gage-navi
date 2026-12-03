"""월 갱신 되돌리기 (T-114, docs/runbooks/monthly-refresh.md).

    python -m jobs.rollback_snapshot --snapshot-id 4 --snapshot-id 5 --snapshot-id 6 --reason "…"

고른 스냅샷을 `rolled_back`으로 표시하고, 앞 스냅샷으로 다시 정규화한 뒤, 되돌린 스냅샷에만 있던
기록을 지운다(정정 요청·숨김이 가리키는 기록은 남긴다). 정정 요청·숨김·방문 측정은 바꾸지 않는다.
이어서 런북대로 `flag_stale_suspects` → `build_history` → `compute_base_rates` → 웹 재생성을 돌린다.
같은 파일을 다시 적용하려면 `jobs.ingest_licenses … --reapply`.
"""

import argparse
import asyncio
import json
import sys
import time

from app.core.db import get_engine
from app.location.normalize.job import NormalizeError
from app.location.normalize.rollback import RollbackError, RollbackResult, rollback_snapshots


async def run(snapshot_ids: list[int], reason: str) -> RollbackResult:
    engine = get_engine()
    try:
        return await rollback_snapshots(engine, snapshot_ids, reason)
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jobs.rollback_snapshot", description="월 갱신 되돌리기")
    parser.add_argument(
        "--snapshot-id", dest="snapshot_ids", type=int, action="append", required=True
    )
    parser.add_argument(
        "--reason", required=True, help="되돌리는 이유 (스냅샷 validation에 남는다)"
    )
    args = parser.parse_args(argv)
    started = time.perf_counter()
    try:
        result = asyncio.run(run(args.snapshot_ids, args.reason))
    except (RollbackError, NormalizeError) as exc:
        print(f"되돌리기 실패: {exc}", file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "job": "rollback_snapshot",
                "rolled_back": list(result.rolled_back),
                "restored": list(result.restored),
                "normalize_applied": result.normalize.applied,
                "records": result.normalize.records,
                "deleted_records": result.deleted_records,
                "kept_referenced_records": result.kept_referenced_records,
                "seconds": round(time.perf_counter() - started, 1),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
