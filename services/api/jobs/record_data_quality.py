"""자료 품질 기록 (T-114, docs/runbooks/monthly-refresh.md) — 개업연도별 개업 30일 안 폐업 비율.

    python -m jobs.record_data_quality [--dir reports/data_quality]

현재 스냅샷의 `license_record` 중 기준율 그룹(`food3`) 기록에서 센다(정의가 `F` — docs/10 §7.0).
`<dir>/short_closures.csv`에 이번 기준일 줄을 바꿔 넣고
`<dir>/README.md`(개업연도 × 기준일 표)를 다시 그린다. 같은 입력이면 같은 결과다.
정의·30일의 출처는 `app/location/stats/quality.py`.
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

import pandas as pd
from sqlalchemy import text

from app.core.db import get_engine
from app.core.snapshot import CURRENT_SNAPSHOTS_SQL, current_as_of
from app.location.kinds import base_rate_kinds
from app.location.stats.quality import merge, read_csv, render, short_closure_rows, to_csv

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DIR = REPO_ROOT / "reports" / "data_quality"
_COLUMNS = ("pnu", "floor", "no_fixed_place", "status", "opened_on", "closed_on")


async def _load() -> tuple[pd.DataFrame, object, str]:
    engine = get_engine()
    try:
        async with engine.connect() as conn:
            as_of = await current_as_of(conn)
            kinds = list(base_rate_kinds())
            ids = sorted(
                int(row.id)
                for row in await conn.execute(text(CURRENT_SNAPSHOTS_SQL))
                if str(row.license_type) in kinds
            )
            rows = (
                await conn.execute(
                    text(
                        f"SELECT {', '.join(_COLUMNS)} FROM license_record "
                        "WHERE license_type = ANY(:kinds)"
                    ),
                    {"kinds": kinds},
                )
            ).all()
    finally:
        await engine.dispose()
    return pd.DataFrame(rows, columns=list(_COLUMNS)), as_of, "/".join(map(str, ids))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jobs.record_data_quality", description="자료 품질 기록")
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    args = parser.parse_args(argv)
    records, as_of, snapshot_ids = asyncio.run(_load())
    if as_of is None:
        print("현재 스냅샷이 없어 기록하지 않았어요.", file=sys.stderr)
        return 1
    new = short_closure_rows(records, as_of, snapshot_ids)  # type: ignore[arg-type]
    args.dir.mkdir(parents=True, exist_ok=True)
    csv_path = args.dir / "short_closures.csv"
    existing = read_csv(csv_path.read_text(encoding="utf-8")) if csv_path.exists() else []
    rows = merge(existing, new)
    csv_path.write_text(to_csv(rows), encoding="utf-8")
    (args.dir / "README.md").write_text(render(rows), encoding="utf-8")
    print(
        json.dumps(
            {
                "job": "record_data_quality",
                "as_of": str(as_of),
                "snapshot_ids": snapshot_ids,
                "years": len(new),
                "as_of_columns": len({(r.as_of, r.snapshot_ids) for r in rows}),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
