"""마이그레이션 0012_floor_source_columns·0013_surge_count_group (T-111, docs/04 §2).

- 0012: `license_record.floor_source`에 `floor_columns`. 내릴 때 그 값을 쓰는 기록이 있으면 멈춘다
- 0013: `closure_surge_day.count_group`(셈 묶음)과 기본 키. 올릴 때 기존 행은 `food3`, 내릴 때
  `food3` 밖 행이 있으면 멈춘다
- 둘 다 기존 데이터를 지우거나 바꾸지 않는다

업소·관리번호·급증일 값은 테스트용 가상 예시다.
"""

import asyncio
from collections.abc import Callable
from typing import Any

import pytest
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from alembic import command

CHECK_VIOLATION = "23514"
UNIQUE_VIOLATION = "23505"
BEFORE, FLOOR_SOURCE, SURGE_GROUP = (
    "0011_license_kind",
    "0012_floor_source_columns",
    "0013_surge_count_group",
)

RECORD = """
    INSERT INTO license_record
      (license_type, mgmt_no, jurisdiction_code, name, status, status_raw, floor, floor_source,
       parse_version)
    VALUES ('general_restaurant', '가상-{number}', '3040000', '가상 예시 업소', 'open', '영업/정상',
            '1', '{source}', '2026.12.4')
"""
SURGE = """
    INSERT INTO closure_surge_day
      ({group_column}jurisdiction_code, closed_on, jurisdiction_label, closure_count, median_daily,
       parse_version)
    VALUES ({group_value}'3130000', '2020-03-09', '마포구', 30, 2.0, '2026.10.1')
"""
DUMP = (
    "SELECT 'record', mgmt_no, floor_source FROM license_record "
    "UNION ALL SELECT 'surge', jurisdiction_code, closed_on::text FROM closure_surge_day "
    "ORDER BY 1, 2, 3"
)


def _run(url: str, statements: list[str], *, commit: bool = False) -> list[Any]:
    """문장들을 한 트랜잭션에서 실행한다(기본은 되돌림). 마지막 문장의 결과 행을 낸다."""

    async def run() -> list[Any]:
        engine = create_async_engine(url, poolclass=NullPool)
        try:
            async with engine.connect() as conn:
                transaction = await conn.begin()
                try:
                    rows: list[Any] = []
                    for statement in statements:
                        result = await conn.execute(text(statement))
                        rows = list(result.all()) if result.returns_rows else []
                    if commit:
                        await transaction.commit()
                    return rows
                finally:
                    if transaction.is_active:
                        await transaction.rollback()
        finally:
            await engine.dispose()

    return asyncio.run(run())


def _sqlstate(error: BaseException) -> object:
    return getattr(getattr(error, "orig", None), "sqlstate", None)


def surge(group: str | None) -> str:
    if group is None:
        return SURGE.format(group_column="", group_value="")
    return SURGE.format(group_column="count_group, ", group_value=f"'{group}', ")


def test_floor_columns_is_a_valid_floor_source(migrated_db_url: str) -> None:
    _run(migrated_db_url, [RECORD.format(number=1, source="floor_columns")])
    with pytest.raises(IntegrityError) as raised:
        _run(migrated_db_url, [RECORD.format(number=2, source="building_floors")])
    assert _sqlstate(raised.value) == CHECK_VIOLATION


def test_same_day_surge_in_two_count_groups(migrated_db_url: str) -> None:
    """같은 관할·같은 날이 두 셈 묶음에 함께 있을 수 있다. 같은 묶음에 두 번은 안 된다.
    셈 묶음을 적지 않은 쓰기는 `food3`(0013 전과 같다)."""
    rows = _run(
        migrated_db_url,
        [
            surge(None),
            surge("display_only"),
            "SELECT count_group FROM closure_surge_day ORDER BY 1",
        ],
    )
    assert [row[0] for row in rows] == ["display_only", "food3"]
    with pytest.raises(IntegrityError) as raised:
        _run(migrated_db_url, [surge("display_only"), surge("display_only")])
    assert _sqlstate(raised.value) == UNIQUE_VIOLATION


def test_upgrade_keeps_existing_rows_and_downgrade_stops_on_new_values(
    empty_db_url: str, make_alembic_config: Callable[[str], Config]
) -> None:
    config = make_alembic_config(empty_db_url)
    command.upgrade(config, BEFORE)
    _run(
        empty_db_url,
        [RECORD.format(number=1, source="jibun_tail"), surge(None)],
        commit=True,
    )
    before = _run(empty_db_url, [DUMP])
    assert len(before) == 2

    command.upgrade(config, "head")
    assert _run(empty_db_url, [DUMP]) == before
    assert _run(empty_db_url, ["SELECT count_group FROM closure_surge_day"]) == [("food3",)]

    # 표시 전용 셈 묶음의 행이 있으면 0013을 내리지 못한다 — 지우거나 합치지 않는다
    _run(empty_db_url, [surge("display_only")], commit=True)
    with pytest.raises(DBAPIError, match="0013을 내릴 수 없어요"):
        command.downgrade(config, FLOOR_SOURCE)
    clear = "DELETE FROM closure_surge_day WHERE count_group = 'display_only'"
    _run(empty_db_url, [clear], commit=True)

    # 원천 층 컬럼으로 정한 기록이 있으면 0012를 내리지 못한다(CHECK가 막는다)
    _run(empty_db_url, [RECORD.format(number=2, source="floor_columns")], commit=True)
    with pytest.raises(IntegrityError) as raised:
        command.downgrade(config, BEFORE)
    assert _sqlstate(raised.value) == CHECK_VIOLATION
    # 0013은 이미 내려갔고(멈춘 것은 0012 단계) 데이터는 그대로다
    assert len(_run(empty_db_url, [DUMP])) == 3
    clear = "DELETE FROM license_record WHERE floor_source = 'floor_columns'"
    _run(empty_db_url, [clear], commit=True)

    command.downgrade(config, BEFORE)
    assert _run(empty_db_url, [DUMP]) == before
    columns = _run(
        empty_db_url,
        [
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'closure_surge_day' AND column_name = 'count_group'"
        ],
    )
    assert columns == []
    with pytest.raises(IntegrityError) as raised:
        _run(empty_db_url, [RECORD.format(number=3, source="floor_columns")])
    assert _sqlstate(raised.value) == CHECK_VIOLATION

    command.upgrade(config, "head")
    assert _run(empty_db_url, [DUMP]) == before
