"""인허가 정규화와 데이터 검증 (docs/50 §2, T-016).

    python -m jobs.normalize_licenses [--unchanged rest_restaurant]

종류별 최신 스냅샷의 `license_raw`를 `license_record`로 정규화하고 DV1~DV10 결과를
`data_snapshot.validation.normalize`에 적는다. 같은 스냅샷으로 다시 실행하면 같은 결과가 된다.

종료 코드 (docs/runbooks/monthly-refresh.md 2단계):
- 0: 모든 스냅샷을 반영했다
- 2: 반영했지만 검증에 실패한 표시 전용 종류는 지난 반영 값으로 두었다(`held_back`, T-140).
  기준율 그룹 종류는 반영됐으니 다음 단계(미갱신 표시·층 이력·기준율)로 간다
- 1: 반영하지 않았다(기준율 그룹 종류의 실패, 섞임 등) — 기존 데이터 그대로
"""

import argparse
import asyncio
import json
import sys
import time

from app.core.db import get_engine
from app.location.kinds import registry
from app.location.normalize.job import NormalizeError, NormalizeResult, run_normalize


def summary(result: NormalizeResult, seconds: float) -> dict[str, object]:
    """실행 결과 한 줄(JSON). 행 내용은 넣지 않는다."""
    return {
        "job": "normalize_licenses",
        "applied": result.applied,
        "records": result.records,
        "surge_days": result.surge_days,
        "declared_unchanged": list(result.declared_unchanged),
        "held_back": [held.as_json() for held in result.held_back],
        "snapshots": [
            {
                "snapshot_id": snapshot.snapshot_id,
                "license_type": snapshot.license_type,
                "status": snapshot.status,
                "failed": snapshot.validation["failed"],
                "warnings": snapshot.validation["warnings"],
                "records": snapshot.validation["records"],
                "non_seoul_excluded": snapshot.validation["non_seoul_excluded"],
                "no_fixed_place": snapshot.validation["no_fixed_place"],
                "floor_conflict": snapshot.validation["floor_conflict"],
                "ho_conflict": snapshot.validation["ho_conflict"],
            }
            for snapshot in result.snapshots
        ],
        "seconds": round(seconds, 1),
    }


async def run(unchanged: tuple[str, ...] = ()) -> NormalizeResult:
    engine = get_engine()
    try:
        return await run_normalize(engine, unchanged=unchanged)
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="jobs.normalize_licenses", description="인허가 정규화와 데이터 검증"
    )
    parser.add_argument(
        "--unchanged",
        action="append",
        default=[],
        choices=registry().codes(),
        help="포털이 이번 달 갱신하지 않아 같은 파일인 종류 (T-114, 런북 2단계). 되풀이 가능",
    )
    args = parser.parse_args(argv)
    started = time.perf_counter()
    if args.unchanged:
        print(f"바뀌지 않은 종류로 지정: {sorted(set(args.unchanged))}", file=sys.stderr)
    try:
        result = asyncio.run(run(tuple(args.unchanged)))
    except NormalizeError as exc:
        print(f"정규화 실패: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary(result, time.perf_counter() - started), ensure_ascii=False))
    if not result.applied:
        return 1
    return 2 if result.held_back else 0


if __name__ == "__main__":
    raise SystemExit(main())
