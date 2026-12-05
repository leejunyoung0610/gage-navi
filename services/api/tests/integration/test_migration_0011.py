"""마이그레이션 0011_license_kind (T-130, docs/04 §2).

등록표 사본, CHECK → 외래 키, 기존 데이터 보존.

업소·관리번호·종류 `virtual_kind`는 테스트용 가상 예시다.
"""

import asyncio
from collections.abc import Callable
from typing import Any

import pytest
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from alembic import command
from app.location.kinds import registry

FOREIGN_KEY_VIOLATION = "23503"
CHECK_VIOLATION = "23514"

SNAPSHOT = """
    INSERT INTO data_snapshot (source, license_type, row_count, status)
    VALUES ('license_file', '{kind}', 0, 'validated') RETURNING id
"""
RECORD = """
    INSERT INTO license_record
      (license_type, mgmt_no, jurisdiction_code, name, status, status_raw, parse_version)
    VALUES ('{kind}', '가상-{number}', '3040000', '가상 예시 업소', 'open', '영업/정상',
            '2026.10.1')
"""
VIRTUAL_KIND = """
    INSERT INTO license_kind (code, name, group_code, base_rate_group, dataset, active)
    VALUES ('virtual_kind', '가상 예시 종류', 'virtual', NULL, NULL, true)
"""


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


def _sqlstate(excinfo: pytest.ExceptionInfo[IntegrityError]) -> object:
    return getattr(excinfo.value.orig, "sqlstate", None)


def test_seeded_kinds_match_the_registry(migrated_db_url: str) -> None:
    rows = _run(
        migrated_db_url,
        [
            "SELECT code, name, group_code, base_rate_group, dataset, active "
            "FROM license_kind ORDER BY code"
        ],
    )
    expected = sorted(
        (k.code, k.name, k.group, k.base_rate_group, k.dataset, k.active) for k in registry().kinds
    )
    assert [tuple(row) for row in rows] == expected


@pytest.mark.parametrize("template", [SNAPSHOT, RECORD.replace("{number}", "1")])
def test_unregistered_kind_is_rejected_by_foreign_key(migrated_db_url: str, template: str) -> None:
    with pytest.raises(IntegrityError) as excinfo:
        _run(migrated_db_url, [template.format(kind="pub")])
    assert _sqlstate(excinfo) == FOREIGN_KEY_VIOLATION


def test_new_kind_needs_only_a_registry_row(migrated_db_url: str) -> None:
    """종류를 더할 때 마이그레이션이 필요 없다: 행 하나를 넣으면 스냅샷·기록을 받는다."""
    _run(
        migrated_db_url,
        [
            VIRTUAL_KIND,
            SNAPSHOT.format(kind="virtual_kind"),
            RECORD.format(kind="virtual_kind", number=1),
        ],
    )


def test_referenced_kind_cannot_be_deleted(migrated_db_url: str) -> None:
    with pytest.raises(IntegrityError) as excinfo:
        _run(
            migrated_db_url,
            [SNAPSHOT.format(kind="bakery"), "DELETE FROM license_kind WHERE code = 'bakery'"],
        )
    assert _sqlstate(excinfo) == FOREIGN_KEY_VIOLATION


def test_existing_food3_data_survives_upgrade_and_downgrade(
    empty_db_url: str, make_alembic_config: Callable[[str], Config]
) -> None:
    """0010 시점의 식품 3종 데이터가 0011을 올리고 내려도 그대로다. 내리면 CHECK가 돌아온다."""
    config = make_alembic_config(empty_db_url)
    command.upgrade(config, "0010_snapshot_rolled_back")
    kinds = ("general_restaurant", "rest_restaurant", "bakery")
    statements = [SNAPSHOT.format(kind=kind) for kind in kinds] + [
        RECORD.format(kind=kind, number=number) for number, kind in enumerate(kinds)
    ]
    _run(empty_db_url, statements, commit=True)
    dump = (
        "SELECT 'snapshot', license_type, status FROM data_snapshot "
        "UNION ALL SELECT 'record', license_type, mgmt_no FROM license_record ORDER BY 1, 2, 3"
    )
    before = _run(empty_db_url, [dump])
    assert len(before) == 6

    command.upgrade(config, "0011_license_kind")
    assert _run(empty_db_url, [dump]) == before

    command.downgrade(config, "0010_snapshot_rolled_back")
    assert _run(empty_db_url, [dump]) == before
    assert _run(empty_db_url, ["SELECT to_regclass('license_kind')"]) == [(None,)]
    with pytest.raises(IntegrityError) as excinfo:
        _run(empty_db_url, [SNAPSHOT.format(kind="pub")])
    assert _sqlstate(excinfo) == CHECK_VIOLATION

    command.upgrade(config, "head")
    assert _run(empty_db_url, [dump]) == before
