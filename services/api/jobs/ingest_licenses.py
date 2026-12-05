"""인허가 파일 적재 (docs/03 D1, §5).

    python -m jobs.ingest_licenses --mode full --type general_restaurant --file PATH

갱신은 월 1회 전체 적재다 (ADR-025). 증분 수집(`--mode incremental`)은 만들지 않는다.
"""

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

from app.core.db import get_engine
from app.location.ingest.license_file import (
    SOURCE_TZ,
    IngestResult,
    LicenseFileError,
    ingest_file,
)
from app.location.kinds import registry


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="jobs.ingest_licenses", description="인허가 파일 적재")
    parser.add_argument("--mode", choices=("full",), required=True)
    parser.add_argument(
        "--type", dest="license_type", choices=registry().active_codes(), required=True
    )
    parser.add_argument("--file", type=Path, required=True, help="원천 CSV 경로")
    parser.add_argument(
        "--reapply",
        action="store_true",
        help="되돌린(rolled_back) 스냅샷과 같은 파일을 새 스냅샷으로 다시 적재한다 (T-114)",
    )
    return parser


def summary(result: IngestResult, license_type: str, seconds: float) -> dict[str, object]:
    """실행 결과 한 줄(JSON). 행 내용은 넣지 않는다."""
    return {
        "job": "ingest_licenses",
        "license_type": license_type,
        "snapshot_id": result.snapshot_id,
        "skipped": result.skipped,
        # 같은 해시 파일 — 포털이 이 종류를 갱신하지 않았거나 같은 파일을 다시 넣었다 (T-114)
        "unchanged_file": result.skipped,
        "row_count": result.row_count,
        "non_seoul_address_rows": result.non_seoul_address_rows,
        "source_updated_max": result.source_updated_max
        and result.source_updated_max.astimezone(SOURCE_TZ).isoformat(),
        "encoding": result.encoding,
        "file_sha256": result.file_sha256,
        "seconds": round(seconds, 1),
    }


async def run(license_type: str, path: Path, reapply: bool = False) -> IngestResult:
    engine = get_engine()
    try:
        return await ingest_file(engine, license_type, path, reapply=reapply)
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    started = time.perf_counter()
    try:
        result = asyncio.run(run(args.license_type, args.file, args.reapply))
    except (LicenseFileError, FileNotFoundError) as exc:
        print(f"적재 실패: {exc}", file=sys.stderr)
        return 1
    if result.skipped:
        print(
            f"바뀌지 않은 파일이에요: 이미 적재된 스냅샷 #{result.snapshot_id}"
            f"({result.existing_status})과 내용이 같아 새로 적재하지 않았어요. "
            "새 달 파일이 맞는지 확인하고, 포털이 이 종류를 갱신하지 않은 것이면 정규화에 "
            f"--unchanged {args.license_type}를 줘요 (docs/runbooks/monthly-refresh.md 2단계).",
            file=sys.stderr,
        )
    line = summary(result, args.license_type, time.perf_counter() - started)
    print(json.dumps(line, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
