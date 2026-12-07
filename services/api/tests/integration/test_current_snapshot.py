"""현재 스냅샷·모형 카드 고르기 (T-114, docs/04 `data_snapshot.status`). 값은 모두 가상 예시다.

재현하려는 경우: 새 달을 갱신해 카드(2026-12, 더 큰 id)를 만든 뒤 되돌리고 2026-10 카드를
다시 계산한다. 카드 저장은 (snapshot_label, method_version) upsert라 2026-10 카드의 id는
그대로다. "id가 가장 큰 카드"를 고르면 기준일은 10월인데 폐업률·구별·업종별 숫자는 새 달
카드에서 나온다.
"""

import asyncio
import json
from collections.abc import Iterator
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from app.core import snapshot
from app.core.ratelimit import lookup_limiter
from app.location.places import queries
from app.location.stats import biz_router, regions_router, router
from app.location.stats.card import compute
from app.main import app
from tests.unit.test_stats_model import AS_OF, SIGUNGU, synthetic

TYPES = ("general_restaurant", "rest_restaurant", "bakery")
KST = ZoneInfo("Asia/Seoul")
OCT = datetime(2026, 10, 7, 22, tzinfo=KST)
DEC = datetime(2026, 12, 2, 22, tzinfo=KST)


def _card_payload(label: str, as_of: date) -> str:
    card = compute(synthetic(seed=3, effect=0.10, floors=200), AS_OF, SIGUNGU, sorted(SIGUNGU)).card
    data = card.data.model_copy(update={"snapshot_label": label, "as_of": as_of})
    return card.model_copy(update={"data": data}).model_dump_json(by_alias=True)


async def _run(engine: AsyncEngine, *statements: tuple[str, dict[str, object]]) -> None:
    async with engine.begin() as conn:
        for sql, params in statements:
            await conn.execute(text(sql), params)


def _snapshot_rows(updated: datetime) -> list[tuple[str, dict[str, object]]]:
    return [
        (
            "INSERT INTO data_snapshot (source, license_type, row_count, status, "
            "source_updated_max) VALUES ('license_file', :t, 1, 'validated', :u)",
            {"t": kind, "u": updated},
        )
        for kind in TYPES
    ]


ROLLBACK = "UPDATE data_snapshot SET status = 'rolled_back' WHERE source_updated_max = :u"
UPSERT_CARD = (
    "INSERT INTO model_card (snapshot_label, method_version, payload) "
    "VALUES (:label, '2026.10.1', CAST(:payload AS JSONB)) "
    "ON CONFLICT (snapshot_label, method_version) DO UPDATE SET payload = EXCLUDED.payload"
)


def _card(label: str, payload: str) -> tuple[str, dict[str, object]]:
    return UPSERT_CARD, {"label": label, "payload": payload}


@pytest.fixture
def engine(migrated_db_url: str) -> Iterator[AsyncEngine]:
    engine = create_async_engine(migrated_db_url, poolclass=NullPool)
    asyncio.run(_run(engine, ("TRUNCATE data_snapshot, model_card, license_record CASCADE", {})))
    yield engine
    asyncio.run(engine.dispose())


async def _current(engine: AsyncEngine) -> tuple[date | None, str | None]:
    async with engine.connect() as conn:
        as_of = await snapshot.current_as_of(conn)
        row = (await conn.execute(text(snapshot.current_card_sql("snapshot_label")))).first()
    return as_of, None if row is None else str(row[0])


def test_rolled_back_month_is_not_current_and_its_card_is_skipped(engine: AsyncEngine) -> None:
    oct_card = _card_payload("2026-10", date(2026, 10, 7))
    dec_card = _card_payload("2026-12", date(2026, 12, 2))
    asyncio.run(
        _run(engine, *_snapshot_rows(OCT), (UPSERT_CARD, {"label": "2026-10", "payload": oct_card}))
    )
    assert asyncio.run(_current(engine)) == (date(2026, 10, 7), "2026-10")

    # 새 달 갱신
    asyncio.run(
        _run(engine, *_snapshot_rows(DEC), (UPSERT_CARD, {"label": "2026-12", "payload": dec_card}))
    )
    assert asyncio.run(_current(engine)) == (date(2026, 12, 2), "2026-12")

    # 되돌리기: 새 달 스냅샷을 rolled_back으로, 10월 카드를 다시 계산(upsert — id 그대로)
    asyncio.run(
        _run(
            engine,
            (
                "UPDATE data_snapshot SET status = 'rolled_back' WHERE source_updated_max = :u",
                {"u": DEC},
            ),
            (UPSERT_CARD, {"label": "2026-10", "payload": oct_card}),
        )
    )
    assert asyncio.run(_current(engine)) == (date(2026, 10, 7), "2026-10")


def test_refresh_window_keeps_previous_card_until_new_one_exists(engine: AsyncEngine) -> None:
    """정규화만 끝나고 기준율을 아직 계산하지 않은 동안은 앞 달 카드를 쓴다."""
    oct_card = _card_payload("2026-10", date(2026, 10, 7))
    asyncio.run(
        _run(engine, *_snapshot_rows(OCT), (UPSERT_CARD, {"label": "2026-10", "payload": oct_card}))
    )
    asyncio.run(_run(engine, *_snapshot_rows(DEC)))
    assert asyncio.run(_current(engine)) == (date(2026, 12, 2), "2026-10")


# 기준율 그룹이 없는 가상 예시 종류 (DB 등록표 사본에만 — 표시 전용)
DISPLAY_KIND = (
    "INSERT INTO license_kind (code, name, group_code, active) "
    "VALUES ('virtual_kind', '가상 예시 종류', 'food', true) ON CONFLICT (code) DO NOTHING",
    {},
)


def _display_snapshot(updated: datetime) -> tuple[str, dict[str, object]]:
    return (
        "INSERT INTO data_snapshot (source, license_type, row_count, status, source_updated_max) "
        "VALUES ('license_file', 'virtual_kind', 1, 'validated', :u)",
        {"u": updated},
    )


def test_lagging_display_kind_does_not_pull_as_of_or_card_back(engine: AsyncEngine) -> None:
    """표시 전용 종류의 현재 스냅샷이 앞 달이어도(검증 실패로 지난 값을 둔 달 등) 기준일·카드 달은
    기준율 그룹 종류의 현재 스냅샷으로 정한다 (T-140 — 구현 중 정함, 사용자 확인 필요)."""
    oct_card = _card_payload("2026-10", date(2026, 10, 7))
    dec_card = _card_payload("2026-12", date(2026, 12, 2))
    asyncio.run(
        _run(
            engine,
            DISPLAY_KIND,
            _display_snapshot(OCT),
            *_snapshot_rows(OCT),
            _card("2026-10", oct_card),
            *_snapshot_rows(DEC),
            _card("2026-12", dec_card),
        )
    )
    assert asyncio.run(_current(engine)) == (date(2026, 12, 2), "2026-12")


def test_display_kind_alone_falls_back_to_all_kinds(engine: AsyncEngine) -> None:
    """기준율 그룹 종류의 현재 스냅샷이 없으면(표시 전용 종류만 있는 DB) 모든 종류로 정한다."""
    asyncio.run(_run(engine, DISPLAY_KIND, _display_snapshot(OCT)))
    assert asyncio.run(_current(engine)) == (date(2026, 10, 7), None)


def test_no_validated_snapshot_means_no_current_card(engine: AsyncEngine) -> None:
    oct_card = _card_payload("2026-10", date(2026, 10, 7))
    asyncio.run(_run(engine, (UPSERT_CARD, {"label": "2026-10", "payload": oct_card})))
    assert asyncio.run(_current(engine)) == (None, None)


@pytest.fixture
def api(engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    for module in (router, regions_router, biz_router, queries):
        monkeypatch.setattr(module, "get_engine", lambda: engine)
    lookup_limiter.reset()
    with TestClient(app) as client:
        yield client
    lookup_limiter.reset()


def test_routers_use_previous_month_card_after_rollback(
    engine: AsyncEngine, api: TestClient
) -> None:
    oct_card = _card_payload("2026-10", date(2026, 10, 7))
    dec_card = _card_payload("2026-12", date(2026, 12, 2))
    asyncio.run(
        _run(
            engine,
            *_snapshot_rows(OCT),
            (UPSERT_CARD, {"label": "2026-10", "payload": oct_card}),
            *_snapshot_rows(DEC),
            (UPSERT_CARD, {"label": "2026-12", "payload": dec_card}),
            (
                "UPDATE data_snapshot SET status = 'rolled_back' WHERE source_updated_max = :u",
                {"u": DEC},
            ),
            (UPSERT_CARD, {"label": "2026-10", "payload": oct_card}),
        )
    )
    card = api.get("/api/v1/stats/model-card").json()["data"]["model_card"]
    assert card["data"]["snapshot_label"] == "2026-10"
    regions = api.get("/api/v1/stats/regions?level=sigungu&parent=11").json()["data"]
    assert regions["closure_rate_basis"]["snapshot_label"] == "2026-10"
    assert regions["count_basis"]["data_as_of"] == "2026-10-07"
    biz = api.get("/api/v1/stats/biz-categories?parent=11").json()["data"]
    assert biz["rate_basis"]["snapshot_label"] == "2026-10"
    assert json.loads(oct_card)["data"]["snapshot_label"] == "2026-10"


def test_failed_stats_keep_card_dates_next_to_rates(engine: AsyncEngine, api: TestClient) -> None:
    """새 달 정규화는 됐는데 기준율 계산이 실패해(판정이 깨져 저장 안 함) 카드가 앞 달인 상태.

    기록 쪽 기준일은 새 달, 폐업률·구별·업종별 값의 기준일은 카드(앞 달)로 따로 나와야 한다.
    """
    oct_card = _card_payload("2026-10", date(2026, 10, 7))
    asyncio.run(
        _run(engine, *_snapshot_rows(OCT), _card("2026-10", oct_card), *_snapshot_rows(DEC))
    )
    stats = api.get("/api/v1/stats/model-card").json()["data"]
    assert stats["coverage"]["data_as_of"] == "2026-12-02"
    assert stats["model_card"]["data"]["as_of"] == "2026-10-07"
    regions = api.get("/api/v1/stats/regions?level=sigungu&parent=11").json()["data"]
    assert regions["count_basis"]["data_as_of"] == "2026-12-02"
    assert regions["closure_rate_basis"]["as_of"] == "2026-10-07"
    assert regions["closure_rate_basis"]["snapshot_label"] == "2026-10"
    biz = api.get("/api/v1/stats/biz-categories?parent=11").json()["data"]
    assert biz["count_basis"]["data_as_of"] == "2026-12-02"
    assert biz["rate_basis"]["as_of"] == "2026-10-07"
