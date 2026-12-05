"""업종 등록표 → DB 동기화 (ADR-033, T-130, docs/04 §2).

    python -m jobs.sync_license_kinds

`app/location/license_kinds.toml`을 `license_kind` 테이블에 옮긴다. 같은 등록표로 다시 실행하면
아무것도 바뀌지 않는다. 데이터가 가리키는 종류를 등록표에서 빼면 아무것도 바꾸지 않고 종료 코드 1.
등록표를 고친 뒤, 새 종류를 적재(`jobs.ingest_licenses`)하기 전에 실행한다.
"""

import argparse
import asyncio
import json
import sys
import time

from app.core.db import get_engine
from app.location.kinds import RegistryError, load_registry
from app.location.kinds_sync import KindSyncError, SyncResult, sync_kinds


async def run() -> SyncResult:
    engine = get_engine()
    try:
        return await sync_kinds(engine, load_registry())
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="jobs.sync_license_kinds", description="업종 등록표를 DB에 옮긴다"
    )
    parser.parse_args(argv)
    started = time.perf_counter()
    try:
        result = asyncio.run(run())
    except (RegistryError, KindSyncError) as exc:
        print(f"동기화 실패: {exc}", file=sys.stderr)
        return 1
    line = {
        "job": "sync_license_kinds",
        "inserted": list(result.inserted),
        "updated": list(result.updated),
        "deleted": list(result.deleted),
        "unchanged": list(result.unchanged),
        "seconds": round(time.perf_counter() - started, 1),
    }
    print(json.dumps(line, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
