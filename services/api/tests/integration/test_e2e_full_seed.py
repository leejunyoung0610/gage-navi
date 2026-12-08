"""e2e-full 시드 (`tests/e2e_full_seed.py`, T-037, docs/50 §8).

e2e-full 작업은 main push·수동 실행에서만 돌므로, 시드가 실제 스키마에 들어가고 API가 그 기록을
보여 주는지는 PR의 통합 시험에서 미리 본다. 다른 기록이 있는 DB·운영 환경에서는 아무것도 바꾸지
않는지도 본다. 필지·업소·계정은 모두 가상 예시다.
"""

import asyncio
from collections.abc import Iterator
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from app.admin import revalidate
from app.core import db
from app.core.ratelimit import correction_limiter, lookup_limiter
from app.location.places import queries
from app.main import app
from tests import e2e_full_seed as seed_module
from tests.e2e_full_seed import PNU, RECORDS, TARGET_NAME, SeedRefused, seed

ENV = {
    "APP_ENV": "ci",
    "E2E_ADMIN_USERNAME": "e2e-admin",  # 가상 예시
    "E2E_ADMIN_PASSWORD": "가상-시험용-비밀번호-1234",  # 가상 예시
}
CSRF = {"X-Admin-Request": "1"}


def run(url: str, env: dict[str, str]) -> dict[str, object]:
    async def work() -> dict[str, object]:
        engine = create_async_engine(url, poolclass=NullPool)
        try:
            return await seed(engine, env)
        finally:
            await engine.dispose()

    return asyncio.run(work())


def scalar(url: str, sql: str) -> Any:
    async def work() -> Any:
        engine = create_async_engine(url, poolclass=NullPool)
        try:
            async with engine.begin() as conn:
                return (await conn.execute(text(sql))).scalar()
        finally:
            await engine.dispose()

    return asyncio.run(work())


@pytest.fixture
def client(migrated_db_url: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    engine: AsyncEngine = create_async_engine(migrated_db_url, poolclass=NullPool)
    monkeypatch.setattr(queries, "get_engine", lambda: engine)
    monkeypatch.setattr(db, "get_engine", lambda: engine)
    monkeypatch.delenv("WEB_REVALIDATE_URL", raising=False)
    lookup_limiter.reset()
    correction_limiter.reset()
    with TestClient(app, base_url="https://testserver") as test_client:  # 세션 쿠키는 Secure
        yield test_client
    lookup_limiter.reset()
    correction_limiter.reset()


def history_names(client: TestClient) -> list[str]:
    response = client.get(f"/api/v1/places/{PNU}/floors/1")
    assert response.status_code == 200, response.text
    return sorted(r["name"] for r in response.json()["data"]["history"])


def test_seed_shows_virtual_records_and_creates_test_admin(
    migrated_db_url: str, client: TestClient
) -> None:
    summary = run(migrated_db_url, ENV)
    assert summary == {
        "seed": "e2e_full",
        "pnu": PNU,
        "floor": "1",
        "records": 3,
        "admin": "created",
        "web_revalidated": None,  # 웹 주소가 없으면 부르지 않는다
    }
    assert "e2e-admin" not in str(summary)  # 사용자명·비밀번호를 출력하지 않는다
    assert history_names(client) == sorted(r.name for r in RECORDS)
    assert all("가상 예시" in r.name for r in RECORDS)
    login = client.post(
        "/admin/v1/login",
        json={"username": ENV["E2E_ADMIN_USERNAME"], "password": ENV["E2E_ADMIN_PASSWORD"]},
        headers=CSRF,
    )
    assert login.status_code == 200


def test_reseed_restores_the_start_state_after_the_flow(
    migrated_db_url: str, client: TestClient
) -> None:
    run(migrated_db_url, ENV)
    target = next(
        r["record_id"]
        for r in client.get(f"/api/v1/places/{PNU}/floors/1").json()["data"]["history"]
        if r["name"] == TARGET_NAME
    )
    created = client.post(
        f"/api/v1/places/{PNU}/corrections",
        json={"kind": "wrong_info", "message": "가상 예시", "floor": "1", "record_id": target},
    )
    assert created.status_code == 201
    client.post(
        "/admin/v1/login",
        json={"username": ENV["E2E_ADMIN_USERNAME"], "password": ENV["E2E_ADMIN_PASSWORD"]},
        headers=CSRF,
    )
    resolved = client.post(
        f"/admin/v1/corrections/{created.json()['data']['id']}/resolve",
        json={"action": "suppress_record", "note": "가상 예시 판단"},
        headers=CSRF,
    )
    assert resolved.status_code == 200
    assert TARGET_NAME not in history_names(client)

    assert run(migrated_db_url, ENV)["admin"] == "updated"
    assert history_names(client) == sorted(r.name for r in RECORDS)
    assert scalar(migrated_db_url, "SELECT count(*) FROM correction_request") == 0
    assert scalar(migrated_db_url, "SELECT count(*) FROM record_suppression") == 0


def test_seed_clears_the_web_cache_when_configured(
    migrated_db_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(request)
        return httpx2.Response(200, json={})

    env = {
        **ENV,
        "WEB_REVALIDATE_URL": "https://web.example.test/api/revalidate",  # 가상 예시
        "REVALIDATE_SECRET": "virtual-secret",  # 가상 예시
    }
    for name in ("WEB_REVALIDATE_URL", "REVALIDATE_SECRET"):
        monkeypatch.setenv(name, env[name])  # app.admin.revalidate는 설정을 환경에서 읽는다
    monkeypatch.setattr(revalidate, "transport", httpx2.MockTransport(handler))
    assert run(migrated_db_url, env)["web_revalidated"] is True
    assert [c.read() for c in calls] == [f'{{"paths":["/place/{PNU}","/place/{PNU}/1"]}}'.encode()]


def test_seed_refuses_a_database_with_other_records(migrated_db_url: str) -> None:
    run(migrated_db_url, ENV)
    insert = (
        "INSERT INTO license_record (license_type, mgmt_no, jurisdiction_code, name, status, "
        "status_raw, parse_version) VALUES ('general_restaurant', 'REAL-1', '3040000', "
        "'가상 예시 다른 기록', 'open', 'open', 'x')"
    )
    scalar(migrated_db_url, insert + " RETURNING id")
    try:
        with pytest.raises(SeedRefused):
            run(migrated_db_url, ENV)
        # 아무것도 지우지 않았다
        assert scalar(migrated_db_url, "SELECT count(*) FROM license_record") == len(RECORDS) + 1
    finally:
        scalar(migrated_db_url, "DELETE FROM license_record WHERE mgmt_no = 'REAL-1' RETURNING 1")


@pytest.mark.parametrize(
    "env",
    [
        {**ENV, "APP_ENV": "prod"},
        {**ENV, "E2E_ADMIN_PASSWORD": "짧은값"},
        {k: v for k, v in ENV.items() if k != "E2E_ADMIN_USERNAME"},
    ],
)
def test_seed_refuses_prod_and_missing_test_credentials(
    migrated_db_url: str, env: dict[str, str]
) -> None:
    with pytest.raises(SeedRefused):
        run(migrated_db_url, env)


def test_seed_values_are_marked_virtual() -> None:
    assert seed_module.MGMT_PREFIX in RECORDS[0].mgmt
    assert seed_module.LEGAL_DONG[2] == "가상구"
