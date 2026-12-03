"""되돌린 스냅샷으로 만든 카드 처리 (T-127). 기록·해시는 모두 가상 예시다.

잘못된 파일로 갱신 → 되돌리기 → 같은 달에 고친 파일(다른 해시)로 다시 갱신하는 순서를 그대로 밟는다.
"""

from datetime import date
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core import snapshot
from app.location.stats.job import BaseRateResult, compute_base_rates
from tests.integration.test_build_history import execute, fetch_all, with_engine
from tests.integration.test_compute_base_rates import load
from tests.unit.test_stats_model import synthetic

OCT, DEC = date(2026, 10, 7), date(2026, 12, 2)
TYPES = ("general_restaurant", "rest_restaurant", "bakery")


def _snapshots(url: str, first_id: int, at: str, sha: str) -> list[int]:
    ids = list(range(first_id, first_id + len(TYPES)))
    execute(
        url,
        *(
            "INSERT INTO data_snapshot (id, source, license_type, row_count, file_sha256, status, "
            f"source_updated_max) VALUES ({i}, 'license_file', '{kind}', 1, '{sha}-{kind}', "
            f"'validated', TIMESTAMPTZ '{at}')"
            for i, kind in zip(ids, TYPES, strict=True)
        ),
    )
    return ids


def _compute(url: str, as_of: date) -> BaseRateResult:
    result: BaseRateResult = with_engine(
        url, lambda engine: compute_base_rates(engine, "2026.10.1", as_of)
    )
    return result


CARD_COLUMNS = "snapshot_label, payload->'data'->'snapshot_ids'"


def _current(url: str) -> tuple[Any, Any]:
    async def work(engine: AsyncEngine) -> tuple[Any, Any]:
        async with engine.connect() as conn:
            row = (await conn.execute(text(snapshot.current_card_sql(CARD_COLUMNS)))).first()
        return (None, None) if row is None else (row[0], row[1])

    result: tuple[Any, Any] = with_engine(url, work)
    return result


def _base_rate_count(url: str, label: str) -> int:
    return int(
        fetch_all(url, f"SELECT count(*) FROM base_rate WHERE snapshot_label = '{label}'")[0][0]
    )


def test_bad_refresh_rollback_then_fixed_file_same_month(migrated_db_url: str) -> None:
    url = migrated_db_url
    execute(url, "TRUNCATE data_snapshot CASCADE")
    load(url, synthetic(seed=1, effect=0.10, floors=600))

    # 2026-10 (현재)
    october = _snapshots(url, 1, "2026-10-07 22:00:00+09", "oct")
    assert _compute(url, OCT).saved
    assert _current(url) == ("2026-10", october)

    # 잘못된 12월 파일로 갱신 → 2026-12 카드
    bad = _snapshots(url, 4, "2026-12-02 22:00:00+09", "bad")
    assert _compute(url, DEC).saved
    assert _current(url) == ("2026-12", bad)

    # 되돌리기 (rollback.py는 카드·base_rate를 건드리지 않는다)
    execute(url, f"UPDATE data_snapshot SET status = 'rolled_back' WHERE id IN {tuple(bad)}")
    assert _current(url) == ("2026-10", october)

    # 같은 달 고친 파일(다른 해시)로 다시 갱신 — 정규화 직후, 재계산 전
    fixed = _snapshots(url, 7, "2026-12-02 22:00:00+09", "fixed")
    assert _current(url) == (
        "2026-10",
        october,
    )  # 되돌린 스냅샷으로 만든 2026-12 카드는 고르지 않는다

    # 재계산: 되돌린 바탕의 카드는 무효로 보고 덮어쓴다(이전 바탕을 출력·기록)
    result = _compute(url, DEC)
    assert result.saved and result.conflict is None
    assert result.replaced_rolled_back == bad
    assert _current(url) == ("2026-12", fixed)
    replaced = fetch_all(
        url,
        "SELECT payload->'data'->'replaced_snapshot_ids' FROM model_card "
        "WHERE snapshot_label = '2026-12'",
    )[0][0]
    assert replaced == bad
    assert _base_rate_count(url, "2026-12") > 0  # base_rate도 새 계산으로 바뀌었다


def test_validated_base_still_blocks_other_calculation(migrated_db_url: str) -> None:
    """바탕이 모두 validated인 같은 라벨 카드는 여전히 덮어쓰지 않는다."""
    url = migrated_db_url
    execute(url, "TRUNCATE data_snapshot CASCADE")
    load(url, synthetic(seed=1, effect=0.10, floors=600))
    _snapshots(url, 1, "2026-10-07 22:00:00+09", "oct")
    first = _snapshots(url, 4, "2026-12-02 22:00:00+09", "dec")
    assert _compute(url, DEC).saved
    # 같은 달 다른 파일이 되돌리기 없이 들어옴
    _snapshots(url, 7, "2026-12-02 23:00:00+09", "dec2")
    result = _compute(url, DEC)
    assert not result.saved and result.conflict is not None
    assert result.replaced_rolled_back is None
    assert _current(url) == ("2026-12", first)
