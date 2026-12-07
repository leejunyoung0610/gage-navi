"""업종 등록표 → `license_kind` 동기화 (T-130, ADR-033).

`virtual_*` 종류·데이터셋 번호 `9999999x`·업소는 테스트용 가상 예시다.
"""

import asyncio
import json
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from alembic import command
from app.core.db import get_engine
from app.location.kinds import Registry, parse_registry, registry
from app.location.kinds_sync import KindSyncError, SyncResult, sync_kinds
from jobs import sync_license_kinds as cli
from tests.license_kinds_seed import SEED_0011

FOOD3 = ("bakery", "general_restaurant", "rest_restaurant")

# 지금 등록표(식품 3종) + 가상 예시 종류 하나
WITH_VIRTUAL = """
[[group]]
code = "food"
name = "음식점·제과점"
shape = "circle"

[[group]]
code = "virtual"
name = "가상 예시 묶음"
shape = "star"

[[kind]]
code = "general_restaurant"
name = "일반음식점"
dataset = "15045016"
group = "food"
base_rate_group = "food3"
no_fixed_place_categories = ["푸드트럭", "이동조리"]
active = true

[[kind]]
code = "rest_restaurant"
name = "휴게음식점"
dataset = "15006730"
group = "food"
base_rate_group = "food3"
no_fixed_place_categories = ["푸드트럭", "이동조리"]
active = true

[[kind]]
code = "bakery"
name = "제과점영업"
dataset = "15044973"
group = "food"
base_rate_group = "food3"
no_fixed_place_categories = ["푸드트럭", "이동조리"]
active = true

[[kind]]
code = "virtual_kind"
name = "가상 예시 종류"
dataset = "99999999"
group = "virtual"
active = true
"""

KINDS = (
    "SELECT code, name, group_code, base_rate_group, dataset, active "
    "FROM license_kind ORDER BY code"
)


@pytest.fixture
def db_url(empty_db_url: str, make_alembic_config: Callable[[str], Config]) -> Iterator[str]:
    """동기화가 커밋하므로 테스트마다 새 DB."""
    command.upgrade(make_alembic_config(empty_db_url), "head")
    yield empty_db_url


def sync(url: str, reg: Registry) -> SyncResult:
    async def run() -> SyncResult:
        engine = create_async_engine(url, poolclass=NullPool)
        try:
            return await sync_kinds(engine, reg)
        finally:
            await engine.dispose()

    return asyncio.run(run())


def execute(url: str, sql: str) -> list[Any]:
    async def run() -> list[Any]:
        engine = create_async_engine(url, poolclass=NullPool)
        try:
            async with engine.begin() as conn:
                result = await conn.execute(text(sql))
                return [tuple(row) for row in result.all()] if result.returns_rows else []
        finally:
            await engine.dispose()

    return asyncio.run(run())


def test_repository_registry_after_migration(db_url: str) -> None:
    """0011 시드 위에서 저장소 등록표를 동기화하면 시드에 없는 종류만 더하고 아무것도 지우지 않는다.

    등록표에 종류를 더해도(T-131·T-111) 그대로 통과한다. 지금(식품 3종)은 바뀌는 것이 없다.
    """
    current = registry()
    seed = {row[0]: row for row in SEED_0011}
    result = sync(db_url, current)
    assert result.deleted == ()
    assert result.inserted == tuple(code for code in current.codes() if code not in seed)
    assert result.updated == tuple(
        k.code
        for k in current.kinds
        if k.code in seed
        and (k.code, k.name, k.group, k.base_rate_group, k.dataset) != seed[k.code]
    )
    again = sync(db_url, current)
    assert (again.inserted, again.updated, again.deleted) == ((), (), ())


def test_sync_is_idempotent(db_url: str) -> None:
    reg = parse_registry(WITH_VIRTUAL)
    first = sync(db_url, reg)
    assert (first.inserted, first.updated, first.deleted) == (("virtual_kind",), (), ())
    after_first = execute(db_url, KINDS)
    assert ("virtual_kind", "가상 예시 종류", "virtual", None, "99999999", True) in after_first

    second = sync(db_url, reg)
    assert (second.inserted, second.updated, second.deleted) == ((), (), ())
    assert second.unchanged == reg.codes()
    assert execute(db_url, KINDS) == after_first


def test_changed_values_are_updated(db_url: str) -> None:
    sync(db_url, parse_registry(WITH_VIRTUAL))
    switched_off = WITH_VIRTUAL.replace(
        'group = "virtual"\nactive = true', 'group = "virtual"\nactive = false'
    )
    assert switched_off != WITH_VIRTUAL
    result = sync(db_url, parse_registry(switched_off))
    assert result.updated == ("virtual_kind",)
    assert execute(db_url, "SELECT active FROM license_kind WHERE code = 'virtual_kind'") == [
        (False,)
    ]


def test_label_only_change_leaves_the_table_alone(db_url: str) -> None:
    """화면 이름 `label`(T-132)은 DB에 옮기지 않는다(docs/04 §2).

    label만 고치면 바뀌는 행이 없다.
    """
    sync(db_url, parse_registry(WITH_VIRTUAL))
    before = execute(db_url, KINDS)
    labelled = WITH_VIRTUAL.replace(
        'name = "가상 예시 종류"\n', 'name = "가상 예시 종류"\nlabel = "가상 예시 화면 이름"\n'
    )
    assert labelled != WITH_VIRTUAL
    result = sync(db_url, parse_registry(labelled))
    assert (result.inserted, result.updated, result.deleted) == ((), (), ())
    assert execute(db_url, KINDS) == before


def test_unreferenced_removed_kind_is_deleted(db_url: str) -> None:
    sync(db_url, parse_registry(WITH_VIRTUAL))
    result = sync(db_url, registry())
    assert result.deleted == ("virtual_kind",)
    # 남는 것은 저장소 등록표의 종류 전부 (T-131부터 식품 3종 밖 후보도 active = false로 있다)
    assert [row[0] for row in execute(db_url, KINDS)] == sorted(registry().codes())


@pytest.mark.parametrize(
    "reference",
    [
        "INSERT INTO data_snapshot (source, license_type, row_count, status) "
        "VALUES ('license_file', 'virtual_kind', 0, 'loaded')",
        "INSERT INTO license_record "
        "(license_type, mgmt_no, jurisdiction_code, name, status, status_raw, parse_version) "
        "VALUES ('virtual_kind', '가상-1', '3040000', '가상 예시 업소', 'open', '영업/정상', "
        "'2026.10.1')",
    ],
    ids=["snapshot", "record"],
)
def test_removing_a_referenced_kind_fails_without_changes(db_url: str, reference: str) -> None:
    sync(db_url, parse_registry(WITH_VIRTUAL))
    execute(db_url, reference)
    before = execute(db_url, KINDS)

    # 등록표에서 가상 종류를 빼면서 기존 종류 이름도 바꾼다 → 한 트랜잭션이라 이름도 바뀌지 않는다
    renamed = registry_text_without_virtual().replace(
        'name = "제과점영업"', 'name = "가상 새 이름"'
    )
    with pytest.raises(KindSyncError, match="virtual_kind"):
        sync(db_url, parse_registry(renamed))
    assert execute(db_url, KINDS) == before


def registry_text_without_virtual() -> str:
    head, _, _ = WITH_VIRTUAL.partition('[[kind]]\ncode = "virtual_kind"')
    return head


def test_cli_prints_result_and_fails_on_referenced_removal(
    db_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_engine.cache_clear()
    try:
        assert cli.main([]) == 0
        line = json.loads(capsys.readouterr().out)
        assert line["job"] == "sync_license_kinds"
        # 0011 시드(식품 3종)에 없는 등록표 종류만 더한다 (T-131 후보 종류)
        seeded = {row[0] for row in SEED_0011}
        added = [code for code in registry().codes() if code not in seeded]
        assert (line["inserted"], line["updated"], line["deleted"]) == (added, [], [])

        # 데이터가 가리키는 종류가 DB에만 있고 등록표에 없으면 종료 코드 1
        execute(
            db_url,
            "INSERT INTO license_kind (code, name, group_code) "
            "VALUES ('virtual_kind', '가상 예시 종류', 'virtual')",
        )
        execute(
            db_url,
            "INSERT INTO data_snapshot (source, license_type, row_count, status) "
            "VALUES ('license_file', 'virtual_kind', 0, 'loaded')",
        )
        get_engine.cache_clear()
        assert cli.main([]) == 1
        assert "virtual_kind" in capsys.readouterr().err
    finally:
        get_engine.cache_clear()
