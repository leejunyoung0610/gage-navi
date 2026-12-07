"""통계 범위 (ADR-033 개정 — 표시용 적재는 허용, 통계는 기준율 그룹만, T-111).

T-130 가드는 기준율 그룹(food3) 밖 종류가 데이터에 있으면 정규화·이력·통계를 멈췄다. T-111부터는
멈추지 않고 계산마다 기록을 고른다(docs/10 §7.0). 여기서는 기준율 그룹이 없는 **가상 예시 종류**
`virtual_kind`의 기록을 식품 기록과 같은 층에 넣고(과거 폐업·동시 영업이 되도록) 통계에 들어가지
않는지 잰다 — 넣기 전과 넣은 뒤의 `record_prior`·층 규모·기준율·모형 카드가 같다. 화면 이력
(`floor_summary`의 표시 값)에는 들어간다. 종류·업소·관리번호·필지는 모두 가상 예시다.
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
from app.location.history.job import build_history
from app.location.kinds import REGISTRY_PATH, parse_registry
from app.location.normalize.job import NormalizeError, run_normalize
from app.location.stats.job import BaseRateResult, compute_base_rates
from tests.integration.test_compute_base_rates import load
from tests.unit.test_stats_model import synthetic

AS_OF = date(2026, 10, 7)
# 저장소 등록표 + 기준율 그룹이 없는 가상 예시 종류 (데이터셋 번호도 가상 예시)
KINDS = parse_registry(
    REGISTRY_PATH.read_text("utf-8")
    + '\n[[kind]]\ncode = "virtual_kind"\nname = "가상 예시 종류"\ndataset = "99999999"\n'
    'group = "food"\nactive = true\n'
)
VIRTUAL_KIND = (
    "INSERT INTO license_kind (code, name, group_code, active) "
    "VALUES ('virtual_kind', '가상 예시 종류', 'food', true) ON CONFLICT (code) DO NOTHING"
)
# 식품 기록이 있는 층마다 가상 예시 종류 두 건: 2005년 전에 폐업(세면 과거 폐업 횟수가 는다)과
# 2000년부터 영업 중(세면 동시 영업 점포 수가 는다)
VIRTUAL_RECORDS = """
INSERT INTO license_record
  (license_type, mgmt_no, jurisdiction_code, name, status, status_raw, opened_on, closed_on,
   pnu, sigungu_code, floor, parse_version)
SELECT 'virtual_kind', '가상-' || f.pnu || '-' || f.floor || '-' || s.status, '3040000',
       '가상 예시 업소', s.status, s.status, DATE '2000-01-01', s.closed_on,
       f.pnu, left(f.pnu, 5), f.floor, '2026.12.4'
FROM (SELECT DISTINCT pnu, floor FROM license_record WHERE floor IS NOT NULL) f
CROSS JOIN (VALUES ('closed', DATE '2004-12-31'), ('open', NULL)) AS s(status, closed_on)
"""
PRIORS = """
SELECT r.license_type, r.mgmt_no, p.prior_closures_floor, p.prior_closures_floor_ex_surge,
       p.max_concurrent_at_open
FROM record_prior p JOIN license_record r ON r.id = p.record_id ORDER BY 1, 2
"""
FLOORS = """
SELECT pnu, floor, record_count, open_now_count, has_concurrent, max_concurrent
FROM floor_summary ORDER BY 1, 2
"""
RATES = """
SELECT scope_code, floor_scale, prior_bucket, n, events, rate FROM base_rate ORDER BY 1, 2, 3
"""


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


def fetch(url: str, sql: str) -> list[tuple[Any, ...]]:
    async def work(engine: AsyncEngine) -> list[tuple[Any, ...]]:
        async with engine.connect() as conn:
            return [tuple(row) for row in await conn.execute(text(sql))]

    result: list[tuple[Any, ...]] = with_engine(url, work)
    return result


def history_and_stats(url: str) -> BaseRateResult:
    async def work(engine: AsyncEngine) -> BaseRateResult:
        await build_history(engine, AS_OF, kinds=KINDS)
        return await compute_base_rates(engine, as_of=AS_OF, kinds=KINDS)

    result: BaseRateResult = with_engine(url, work)
    return result


SNAPSHOT = (
    "INSERT INTO data_snapshot (source, license_type, row_count, status) "
    "VALUES ('license_file', '{kind}', 0, '{status}')"
)


def test_kind_outside_base_rate_group_never_enters_statistics(db_url: str) -> None:
    load(db_url, synthetic(seed=1, effect=0.10, floors=300))
    execute(
        db_url,
        "INSERT INTO legal_dong (code, sido, sigungu, full_name) VALUES "
        "('1144010700', '서울특별시', '마포구', '서울특별시 마포구 가상동')",
        VIRTUAL_KIND,
    )
    before = history_and_stats(db_url)
    priors, floors, rates = fetch(db_url, PRIORS), fetch(db_url, FLOORS), fetch(db_url, RATES)
    assert before.computation.card.data.n > 0 and rates

    execute(db_url, VIRTUAL_RECORDS)
    added = fetch(db_url, "SELECT count(*) FROM license_record WHERE license_type = 'virtual_kind'")
    assert added[0][0] == 2 * len(floors)
    after = history_and_stats(db_url)

    # 통계: 과거 폐업 횟수·개업일까지의 층 규모·기준율·모형 카드가 그대로다
    assert fetch(db_url, PRIORS) == priors  # 가상 예시 종류는 record_prior에 행이 없다
    assert fetch(db_url, RATES) == rates
    assert after.computation.card == before.computation.card
    assert after.computation.rates == before.computation.rates
    # 화면 이력: 기록 수·영업 중 수·동시 영업 알림에는 들어가고, 화면 층 규모(통계)에는 들지 않는다
    now = {(row[0], row[1]): row[2:] for row in fetch(db_url, FLOORS)}
    for pnu, floor, count, open_now, _concurrent, scale in floors:
        assert now[(pnu, floor)] == (count + 2, open_now + 1, True, scale)


def test_normalize_does_not_stop_on_a_kind_outside_food3(db_url: str) -> None:
    """T-130 가드처럼 "T-111"로 멈추지 않는다 — 스냅샷이 있으면 정규화 단계로 간다."""
    execute(
        db_url,
        VIRTUAL_KIND,
        SNAPSHOT.format(kind="general_restaurant", status="loaded"),
        SNAPSHOT.format(kind="virtual_kind", status="loaded"),
    )
    # 원본 행·법정동이 없어 다음 단계(법정동)에서 멈춘다 = 종류 때문에 멈추지 않았다
    with pytest.raises(NormalizeError, match="legal_dong"):
        with_engine(db_url, lambda engine: run_normalize(engine, kinds=KINDS))


@pytest.mark.parametrize("status", ["failed", "rolled_back"])
def test_failed_or_rolled_back_snapshot_is_not_a_target(db_url: str, status: str) -> None:
    """정규화 대상(종류별 최신 loaded·validated)이 아닌 스냅샷은 고르지 않는다."""
    execute(db_url, VIRTUAL_KIND, SNAPSHOT.format(kind="virtual_kind", status=status))
    with pytest.raises(NormalizeError, match="적재된 스냅샷이 없습니다"):
        with_engine(db_url, lambda engine: run_normalize(engine, kinds=KINDS))
