"""같은 달 라벨의 카드를 다른 바탕 스냅샷으로 덮어쓰지 않기 (T-114, ADR-004).

기록은 모두 가상 예시다.

`--unchanged`로 한 종류만 앞 달로 둔 달에는 기준일(현재 스냅샷 중 가장 이른 값)이 앞 달이라
카드 라벨이 앞 달과 같아진다. 그대로 저장하면 (snapshot_label, method_version) upsert가 기존 카드와
`base_rate`를 섞인 데이터로 계산한 값으로 덮어쓴다.
"""

from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.db import get_engine
from jobs import compute_base_rates as cli
from tests.integration.test_build_history import execute, fetch_all, with_engine
from tests.integration.test_compute_base_rates import load, run
from tests.unit.test_stats_model import synthetic

SNAPSHOT = (
    "INSERT INTO data_snapshot (id, source, license_type, row_count, status, source_updated_max) "
    "VALUES ({id}, 'license_file', '{kind}', 1, '{status}', TIMESTAMPTZ '{at}')"
)
OCT = "2026-10-07 22:00:00+09"


def _snapshots(url: str, *rows: tuple[int, str, str, str]) -> None:
    execute(
        url,
        *(SNAPSHOT.format(id=i, kind=kind, status=status, at=at) for i, kind, status, at in rows),
    )


def _card(url: str) -> tuple[Any, Any]:
    row = fetch_all(
        url,
        "SELECT payload->'data'->'snapshot_ids', payload::text FROM model_card "
        "WHERE method_version = '2026.10.1'",
    )[0]
    return row[0], row[1]


def _base_rates(url: str) -> list[Any]:
    return fetch_all(
        url, "SELECT scope_code, prior_bucket, floor_scale, n, rate FROM base_rate ORDER BY 1, 2, 3"
    )


def _reset(url: str) -> None:
    # data_snapshot을 비우면(CASCADE) license_record도 비워지므로 먼저 비우고 기록을 넣는다
    execute(url, "TRUNCATE data_snapshot CASCADE")
    load(url, synthetic(seed=1, effect=0.10, floors=600))
    _snapshots(
        url,
        (1, "general_restaurant", "validated", OCT),
        (2, "rest_restaurant", "validated", OCT),
        (3, "bakery", "validated", OCT),
    )


def test_same_label_with_different_snapshots_is_not_overwritten(migrated_db_url: str) -> None:
    _reset(migrated_db_url)
    first = run(migrated_db_url)
    assert first.saved and first.conflict is None
    ids, payload = _card(migrated_db_url)
    assert ids == [1, 2, 3]
    rates = _base_rates(migrated_db_url)

    # 일반음식점만 새 스냅샷(같은 달 라벨로 계산된다 — --unchanged와 같은 상황)
    _snapshots(migrated_db_url, (4, "general_restaurant", "validated", "2026-12-02 22:00:00+09"))
    execute(migrated_db_url, "UPDATE license_record SET name = '바뀐 가상업소' WHERE id % 7 = 0")
    second = run(migrated_db_url)
    assert not second.saved
    assert second.conflict is not None and "[1, 2, 3]" in second.conflict
    assert "[2, 3, 4]" in second.conflict
    assert _card(migrated_db_url) == (ids, payload)  # 카드 그대로
    assert _base_rates(migrated_db_url) == rates  # base_rate 그대로


def test_same_snapshots_recompute_proceeds(migrated_db_url: str) -> None:
    """되돌린 뒤 재계산처럼 바탕 스냅샷이 같으면 그대로 저장한다."""
    _reset(migrated_db_url)
    assert run(migrated_db_url).saved
    _snapshots(migrated_db_url, (4, "general_restaurant", "validated", "2026-12-02 22:00:00+09"))
    execute(migrated_db_url, "UPDATE data_snapshot SET status = 'rolled_back' WHERE id = 4")
    again = run(migrated_db_url)
    assert again.saved and again.conflict is None
    assert _card(migrated_db_url)[0] == [1, 2, 3]


def test_card_without_recorded_snapshots_is_replaced_with_notice(migrated_db_url: str) -> None:
    """T-114 전 카드(바탕 스냅샷 기록 없음)는 덮어쓰고 알린다.

    운영 DB에는 없다(처음 적재가 T-114 뒤).
    """
    _reset(migrated_db_url)
    assert run(migrated_db_url).saved

    async def strip(engine: AsyncEngine) -> None:
        async with engine.begin() as conn:
            await conn.execute(
                text("UPDATE model_card SET payload = payload #- '{data,snapshot_ids}'")
            )

    with_engine(migrated_db_url, strip)
    assert _card(migrated_db_url)[0] is None
    result = run(migrated_db_url)
    assert result.saved and result.conflict is None
    assert result.replaced_unrecorded
    assert _card(migrated_db_url)[0] == [1, 2, 3]


def test_cli_stops_with_reason_and_keeps_report(
    migrated_db_url: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: Any
) -> None:
    _reset(migrated_db_url)
    assert run(migrated_db_url).saved
    _snapshots(migrated_db_url, (4, "general_restaurant", "validated", "2026-12-02 22:00:00+09"))
    monkeypatch.setenv("DATABASE_URL", migrated_db_url)
    get_engine.cache_clear()
    out = tmp_path / "base_rates.md"
    try:
        code = cli.main(["--as-of", "2026-10-07", "--out", str(out)])
    finally:
        get_engine.cache_clear()
    assert code == cli.EXIT_SNAPSHOT_CONFLICT
    assert "저장하지 않았습니다" in capsys.readouterr().err
    assert not out.exists()  # 섞인 값으로 리포트를 쓰지 않는다
