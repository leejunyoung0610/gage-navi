"""갱신 전후 비교 기록 (T-114, docs/runbooks/monthly-refresh.md).

    python -m jobs.refresh_summary snapshot --out /tmp/refresh-before.json
    python -m jobs.refresh_summary compare /tmp/refresh-before.json /tmp/refresh-after.json \\
        --title "2026-12 갱신" --append reports/refresh_log.md

`snapshot`은 현재 스냅샷·현재 모형 카드 기준의 행 수·기준율·구 색 구간 수 등을 JSON으로 찍는다.
`compare`는 두 JSON을 나란히 놓은 표를 출력하고(`--append`면 파일 끝에 붙인다). 기준값은 없다.
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import text

from app.core.db import get_engine
from app.core.snapshot import CURRENT_SNAPSHOTS_SQL, current_as_of, current_card_sql
from app.location.stats.refresh_summary import compare_table, summary_from

_VISIBLE = (
    "FROM license_record r WHERE r.pnu IS NOT NULL AND NOT r.no_fixed_place "
    "AND NOT EXISTS (SELECT 1 FROM record_suppression x WHERE x.record_id = r.id)"
)
_COUNTS = {
    "license_records": "SELECT count(*) FROM license_record",
    "visible_records": f"SELECT count(*) {_VISIBLE}",
    "open_now": f"SELECT count(*) {_VISIBLE} AND r.status = 'open'",
    "parcels": "SELECT count(*) FROM parcel",
    "floors": "SELECT count(*) FROM floor_summary",
    "suppressed": "SELECT count(*) FROM record_suppression",
    "corrections": "SELECT count(*) FROM correction_request",
}


async def collect() -> dict[str, Any]:
    engine = get_engine()
    try:
        async with engine.connect() as conn:
            as_of = await current_as_of(conn)
            snapshots = sorted(
                (int(r.id), r.license_type) for r in await conn.execute(text(CURRENT_SNAPSHOTS_SQL))
            )
            ids = [snapshot_id for snapshot_id, _ in snapshots]
            raw_rows = (
                await conn.execute(
                    text(
                        "SELECT coalesce(sum(row_count), 0) FROM data_snapshot WHERE id = ANY(:i)"
                    ),
                    {"i": ids},
                )
            ).scalar_one()
            raw: dict[str, Any] = {
                "as_of": None if as_of is None else as_of.isoformat(),
                "snapshot_ids": "/".join(map(str, ids)),
                "raw_rows": int(raw_rows),
            }
            for key, sql in _COUNTS.items():
                raw[key] = int((await conn.execute(text(sql))).scalar_one())
            card = (
                await conn.execute(
                    text(current_card_sql("snapshot_label, method_version, payload"))
                )
            ).first()
            raw["card"] = None if card is None else card[2]
            raw["base_rate_rows"] = (
                None
                if card is None
                else int(
                    (
                        await conn.execute(
                            text(
                                "SELECT count(*) FROM base_rate "
                                "WHERE snapshot_label = :l AND method_version = :m"
                            ),
                            {"l": card[0], "m": card[1]},
                        )
                    ).scalar_one()
                )
            )
    finally:
        await engine.dispose()
    return summary_from(raw)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jobs.refresh_summary", description="갱신 전후 비교 기록")
    sub = parser.add_subparsers(dest="command", required=True)
    snap = sub.add_parser("snapshot")
    snap.add_argument("--out", type=Path, required=True)
    comp = sub.add_parser("compare")
    comp.add_argument("before", type=Path)
    comp.add_argument("after", type=Path)
    comp.add_argument("--title", required=True)
    comp.add_argument("--append", type=Path, default=None)
    args = parser.parse_args(argv)
    if args.command == "snapshot":
        summary = asyncio.run(collect())
        args.out.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
        print(
            json.dumps(
                {"job": "refresh_summary", "out": str(args.out), **summary}, ensure_ascii=False
            )
        )
        return 0
    before = json.loads(args.before.read_text(encoding="utf-8"))
    after = json.loads(args.after.read_text(encoding="utf-8"))
    table = compare_table(before, after, args.title)
    if args.append is not None:
        with args.append.open("a", encoding="utf-8") as handle:
            handle.write("\n" + table)
    sys.stdout.write(table)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
