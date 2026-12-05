"""기준율 그룹(food3) 밖 종류가 데이터에 있으면 정규화·이력·통계가 멈춘다 (T-130, ADR-033).

적재 입구의 가드는 test_ingest_licenses. 여기서는 입구를 거치지 않은 데이터(직접 넣은 행)로 잰다.

T-111에서 표시용 이력과 통계용 기록을 나누기 전까지, 새 종류가 사전 등록한 기준율·판정을 말없이
바꾸지 않게 하는 가드다. 종류 `virtual_kind`·업소·관리번호는 테스트용 가상 예시다.
"""

import asyncio
from collections.abc import Awaitable, Callable, Iterator
from datetime import date
from typing import Any

import pytest
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from alembic import command
from app.location.history.job import HistoryBuildError, build_history
from app.location.normalize.job import NormalizeError, run_normalize
from app.location.stats.job import compute_base_rates

VIRTUAL_KIND = (
    "INSERT INTO license_kind (code, name, group_code) "
    "VALUES ('virtual_kind', '가상 예시 종류', 'virtual')"
)
VIRTUAL_RECORD = (
    "INSERT INTO license_record "
    "(license_type, mgmt_no, jurisdiction_code, name, status, status_raw, parse_version) "
    "VALUES ('virtual_kind', '가상-1', '3040000', '가상 예시 업소', 'open', '영업/정상', "
    "'2026.10.1')"
)


@pytest.fixture
def db_url(empty_db_url: str, make_alembic_config: Callable[[str], Config]) -> Iterator[str]:
    command.upgrade(make_alembic_config(empty_db_url), "head")
    yield empty_db_url


def with_engine(url: str, work: Callable[[AsyncEngine], Awaitable[Any]]) -> Any:
    async def run() -> Any:
        engine = create_async_engine(url, poolclass=NullPool)
        try:
            return await work(engine)
        finally:
            await engine.dispose()

    return asyncio.run(run())


def execute(url: str, *statements: str) -> None:
    async def work(engine: AsyncEngine) -> None:
        async with engine.begin() as conn:
            for statement in statements:
                await conn.execute(text(statement))

    with_engine(url, work)


def count(url: str, table: str) -> int:
    async def work(engine: AsyncEngine) -> int:
        async with engine.connect() as conn:
            return int((await conn.execute(text(f"SELECT count(*) FROM {table}"))).scalar_one())

    result: int = with_engine(url, work)
    return result


SNAPSHOT = (
    "INSERT INTO data_snapshot (source, license_type, row_count, status) "
    "VALUES ('license_file', '{kind}', 0, '{status}')"
)


def test_normalize_stops_when_food3_and_a_kind_outside_are_mixed(db_url: str) -> None:
    execute(
        db_url,
        VIRTUAL_KIND,
        SNAPSHOT.format(kind="general_restaurant", status="loaded"),
        SNAPSHOT.format(kind="virtual_kind", status="loaded"),
    )
    with pytest.raises(NormalizeError, match=r"virtual_kind.*T-111"):
        with_engine(db_url, run_normalize)
    assert count(db_url, "license_record") == 0


@pytest.mark.parametrize("status", ["failed", "rolled_back"])
def test_failed_or_rolled_back_snapshot_outside_food3_does_not_block(
    db_url: str, status: str
) -> None:
    """정규화 대상(종류별 최신 loaded·validated)이 아닌 스냅샷은 가드에 걸리지 않는다."""
    execute(db_url, VIRTUAL_KIND, SNAPSHOT.format(kind="virtual_kind", status=status))
    # 가드가 아니라 "적재된 스냅샷이 없다"로 멈춘다 = 그 스냅샷은 대상에서 빠졌다
    with pytest.raises(NormalizeError, match="적재된 스냅샷이 없습니다"):
        with_engine(db_url, run_normalize)


def test_history_and_stats_stop_on_a_kind_outside_food3(db_url: str) -> None:
    execute(db_url, VIRTUAL_KIND, VIRTUAL_RECORD)
    as_of = date(2026, 10, 7)
    with pytest.raises(HistoryBuildError, match=r"virtual_kind.*T-111"):
        with_engine(db_url, lambda engine: build_history(engine, as_of))
    with pytest.raises(HistoryBuildError, match=r"virtual_kind.*T-111"):
        with_engine(db_url, lambda engine: compute_base_rates(engine, as_of=as_of))
    assert (count(db_url, "floor_summary"), count(db_url, "base_rate")) == (0, 0)
