"""표시 전용 종류가 층·필지 응답에 보인다 (T-111, docs/30 §2, docs/10 §7.0).

한 층에 식품 기록과 미용업·PC방 기록이 함께 있다. 응답에는 모두 나오고(`license_kinds`에 이름·그룹),
기준율 카드의 과거 폐업 횟수·층 규모(통계)에는 식품 기록만 들어간다. 등록취소·전출 기록은
`status_label`을 받는다. 2층에는 이용업 기록만 있다(표시 전용 종류만 있는 층 — 화면이 기준율 카드를
숨기는 층, docs/40 §4.4-3). 필지·업소·날짜·기준율은 모두 가상 예시다. 등록표는 저장소 등록표다.
"""

import asyncio
import json
from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.ratelimit import lookup_limiter
from app.location.history.job import build_history
from app.location.kinds import registry
from app.location.kinds_sync import sync_kinds
from app.location.places import queries
from app.main import app

PNU = "1121510700100470001"
AS_OF = date(2026, 10, 7)
METHOD, SNAPSHOT = "2026.10.1", "2026-10"
CANCELLED, TRANSFERRED = "취소/말소/만료/정지/중지", "제외/삭제/전출"

# (id, 종류, 관리번호, 상태, 원문 상태, 개업일, 폐업일, 급증일)
RECORDS = [
    (1, "general_restaurant", "F0", "closed", "폐업", "2005-01-01", "2007-06-30", False),
    (2, "general_restaurant", "F1", "closed", "폐업", "2010-01-01", "2012-03-31", True),
    (3, "general_restaurant", "F2", "open", "영업/정상", "2013-01-01", None, False),
    # 미용업: 폐업 둘(하나는 그날 미용·이용·PC방 묶음의 급증일), 식당 F2와 함께 영업 중인 하나
    (4, "beauty", "H0", "closed", "폐업", "2006-01-01", "2007-12-31", False),
    (5, "beauty", "H1", "closed", "폐업", "2008-01-01", "2012-03-31", True),
    (6, "beauty", "H2", "open", "영업/정상", "2012-06-01", None, False),
    # PC방: 등록취소(끝 날짜 모름), 전출
    (7, "pc_room", "3040000-P1", "other", CANCELLED, "2009-01-01", None, False),
    (8, "pc_room", "3040000-P2", "other", TRANSFERRED, "2014-01-01", "2015-01-01", False),
]  # fmt: skip


def _statements() -> list[str]:
    statements = [
        "TRUNCATE license_record, floor_summary, parcel, data_snapshot, legal_dong, "
        "closure_surge_day, record_suppression, base_rate, model_card CASCADE",
        "INSERT INTO legal_dong (code, sido, sigungu, eupmyeondong, full_name) VALUES "
        "('1121510700', '서울특별시', '가상구', '가상동', '서울특별시 가상구 가상동')",
        "INSERT INTO data_snapshot (source, license_type, row_count, status, source_updated_max) "
        "VALUES ('license_file', 'general_restaurant', 3, 'validated', '2026-10-07 22:47:53+09')",
        # 같은 관할·같은 날의 급증일이 두 셈 묶음에 있다 (docs/10 §5)
        "INSERT INTO closure_surge_day (count_group, jurisdiction_code, closed_on, "
        "jurisdiction_label, closure_count, median_daily, parse_version) VALUES "
        "('food3', '3040000', '2012-03-31', '가상구', 412, 3.0, 'v'), "
        "('display_only', '3040000', '2012-03-31', '가상구', 35, 1.0, 'v')",
    ]
    for rid, kind, mgmt, status, raw, opened, closed, bulk in RECORDS:
        statements.append(
            "INSERT INTO license_record (id, license_type, mgmt_no, jurisdiction_code, name, "
            "status, status_raw, opened_on, closed_on, pnu, sigungu_code, floor, bulk_closure, "
            f"parse_version) VALUES ({rid}, '{kind}', '{mgmt}', '3040000', '가상 예시 {mgmt}', "
            f"'{status}', '{raw}', '{opened}', {'NULL' if closed is None else repr(closed)}, "
            f"'{PNU}', '11215', '1', {str(bulk).lower()}, 'v')"
        )
    # 2층: 이용업 폐업 기록 하나뿐 (표시 전용 종류만 있는 층)
    statements.append(
        "INSERT INTO license_record (id, license_type, mgmt_no, jurisdiction_code, name, "
        "status, status_raw, opened_on, closed_on, pnu, sigungu_code, floor, bulk_closure, "
        "parse_version) VALUES (9, 'barber', 'B0', '3040000', '가상 예시 B0', 'closed', '폐업', "
        f"'2009-03-01', '2011-05-31', '{PNU}', '11215', '2', false, 'v')"
    )
    # 필지가 없는 미용업 기록·고정 자리가 없는 PC방 기록은 이력에 보이지 않는다(`H` 밖)
    statements.append(
        "INSERT INTO license_record (id, license_type, mgmt_no, jurisdiction_code, name, "
        "status, status_raw, parse_version) VALUES "
        "(10, 'beauty', 'H9', '3040000', '가상 예시 H9', 'open', '영업/정상', 'v')"
    )
    card = json.dumps({"by_floor_scale": {"single": {"holds": True}}})
    statements.append(
        f"INSERT INTO model_card (snapshot_label, method_version, payload) "
        f"VALUES ('{SNAPSHOT}', '{METHOD}', '{card}')"
    )
    for bucket, n in (("0", 900), ("1", 800), ("2", 700)):
        statements.append(
            "INSERT INTO base_rate (snapshot_label, method_version, scope_code, floor_scale, "
            f"prior_bucket, n, events, rate, ci_low, ci_high, cohort_from, cohort_to) VALUES "
            f"('{SNAPSHOT}', '{METHOD}', '11215', 'single', '{bucket}', {n}, 1, 0.3, 0.2, 0.4, "
            "'2005-01-01', '2023-10-08')"
        )
    return statements


@pytest.fixture
def api(migrated_db_url: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    async def seed() -> None:
        engine = create_async_engine(migrated_db_url, poolclass=NullPool)
        try:
            await sync_kinds(engine, registry())  # 표시 전용 종류를 license_kind에 (T-130)
            async with engine.begin() as conn:
                for statement in _statements():
                    await conn.execute(text(statement))
            await build_history(engine, AS_OF)
        finally:
            await engine.dispose()

    asyncio.run(seed())
    engine: AsyncEngine = create_async_engine(migrated_db_url, poolclass=NullPool)
    monkeypatch.setattr(queries, "get_engine", lambda: engine)
    lookup_limiter.reset()
    with TestClient(app) as client:
        yield client
    lookup_limiter.reset()


def kind(code: str) -> dict[str, Any]:
    current = registry()
    entry = current.get(code)
    group = current.group(entry.group)
    return {
        "code": code,
        "name": entry.name,
        "label": entry.label,
        "group": {"code": group.code, "name": group.name, "shape": group.shape},
    }


def test_floor_shows_food_and_display_records_with_their_kinds(api: TestClient) -> None:
    response = api.get(f"/api/v1/places/{PNU}/floors/1")
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    history = {record["record_id"]: record for record in data["history"]}
    assert sorted(history) == [rid for rid, *_ in RECORDS]
    assert [history[rid]["license_type"] for rid in (1, 4, 7)] == [
        "general_restaurant",
        "beauty",
        "pc_room",
    ]
    # 업종 이름·그룹은 응답에 한 번, 등록표 순서 (T-132). 그룹 이름은 2026-12-08 사용자 결정
    assert data["license_kinds"] == [kind("general_restaurant"), kind("beauty"), kind("pc_room")]
    assert data["license_kinds"][1]["group"]["name"] == "미용·이용"
    assert data["license_kinds"][2]["group"]["name"] == "노래방·PC방"
    # 그룹 모양은 그룹마다 다르다 (T-111 — 화면이 색 대신 글자·모양으로 가른다)
    assert [entry["group"]["shape"] for entry in data["license_kinds"]] == [
        "circle",
        "triangle",
        "diamond",
    ]
    # 기준율 카드의 기준 업종 (T-111): 이 층 기록과 상관없이 식품 3종, 등록표 순서
    assert data["base_rate_kinds"] == [
        kind("general_restaurant"),
        kind("rest_restaurant"),
        kind("bakery"),
    ]
    # 급증일 설명은 기록 종류의 셈 묶음 행 (같은 관할·같은 날)
    assert history[2]["bulk_closure_detail"] == {
        "jurisdiction_label": "가상구",
        "closure_count": 412,
    }
    assert history[5]["bulk_closure_detail"] == {
        "jurisdiction_label": "가상구",
        "closure_count": 35,
    }
    # 등록취소·전출의 화면 이름. 등록취소의 끝 날짜를 모르면 기간도 모른다
    assert (history[7]["status_label"], history[7]["tenure_days"]) == ("등록취소", None)
    assert (history[8]["status_label"], history[8]["tenure_days"]) == ("전출", 365)
    assert {history[rid]["status_label"] for rid in (1, 2, 3, 4, 5, 6)} == {None}


def test_display_records_stay_out_of_the_base_rate_card(api: TestClient) -> None:
    data = api.get(f"/api/v1/places/{PNU}/floors/1").json()["data"]
    # 화면 이력 값은 모든 종류: 기록 8건, 영업 중 2건(식당 F2·미용실 H2), 둘이 함께 영업했다
    summary = data["summary"]
    assert (summary["record_count"], summary["open_now_count"]) == (8, 2)
    assert summary["has_concurrent"] is True
    assert "multiple_units_possible" in data["notices"]
    # 통계 값은 식품 기록만: 층 규모 단독(식당끼리는 겹치지 않았다), 과거 폐업 = F0 하나
    # (F1은 급증일 폐업, 미용실 폐업 H0·H1은 세지 않는다)
    assert summary["max_concurrent"] == 1
    rate = data["base_rate"]
    assert (rate["floor_scale"], rate["prior_closures_now"], rate["bucket"]) == ("single", 1, "1")
    assert rate["primary"]["n"] == 800


def test_display_only_floor_has_no_base_rate_kind_records(api: TestClient) -> None:
    """표시 전용 종류만 있는 층 (docs/10 §7.0, docs/40 §4.4-3 — 2026-12-08 사용자 결정).

    API는 기준율 카드를 그대로 준다(단독·0회 — `G` 기록이 없다). 화면은 `history`에
    `base_rate_kinds` 종류가 없는 것을 보고 카드를 숨긴다. 이 시험은 화면이 그렇게 판단할 값이
    응답에 있는지 본다.
    """
    response = api.get(f"/api/v1/places/{PNU}/floors/2")
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert [record["license_type"] for record in data["history"]] == ["barber"]
    assert data["license_kinds"] == [kind("barber")]
    stats_kinds = {entry["code"] for entry in data["base_rate_kinds"]}
    assert stats_kinds == {"general_restaurant", "rest_restaurant", "bakery"}
    assert not {record["license_type"] for record in data["history"]} & stats_kinds
    summary, rate = data["summary"], data["base_rate"]
    assert (summary["record_count"], summary["max_concurrent"]) == (1, 1)
    assert (rate["floor_scale"], rate["prior_closures_now"], rate["bucket"]) == ("single", 0, "0")


def test_coverage_lists_kinds_with_visible_records(
    api: TestClient, migrated_db_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """데이터 규모의 업종 목록 (docs/30 `coverage.license_kinds`, T-111): `H`에 기록이 있는 종류,
    등록표 순서. 필지가 없는 기록만 있는 종류는 없다 — 여기서는 미용업이 다른 기록으로 들어 있다."""
    from app.location.stats import router as stats_router

    engine = create_async_engine(migrated_db_url, poolclass=NullPool)
    monkeypatch.setattr(stats_router, "get_engine", lambda: engine)

    async def run(statement: str) -> None:
        async with engine.begin() as conn:
            await conn.execute(text(statement))

    # 시드의 모형 카드는 층 규모 판정만 든 가상 값이라 응답 형식에 맞지 않는다 → 지운다
    asyncio.run(run("DELETE FROM model_card"))
    coverage = api.get("/api/v1/stats/model-card").json()["data"]["coverage"]
    assert coverage["record_count"] == 9  # 1층 8건 + 2층 1건 (필지 없는 10번은 빠진다)
    assert coverage["license_kinds"] == [
        kind("general_restaurant"),
        kind("beauty"),
        kind("barber"),
        kind("pc_room"),
    ]

    # 보이는 기록이 숨겨지면 그 종류는 목록에서 빠진다
    asyncio.run(run("INSERT INTO record_suppression (record_id, reason) VALUES (9, '가상')"))
    coverage = api.get("/api/v1/stats/model-card").json()["data"]["coverage"]
    assert [entry["code"] for entry in coverage["license_kinds"]] == [
        "general_restaurant",
        "beauty",
        "pc_room",
    ]


def test_parcel_lists_display_kinds_on_the_building_section(api: TestClient) -> None:
    response = api.get(f"/api/v1/places/{PNU}")
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["floors"] == [
        {
            "floor": "1",
            "record_count": 8,
            "open_now_count": 2,
            "open_now_license_types": ["general_restaurant", "beauty"],
            "last_closed_on": "2012-03-31",
        },
        {
            "floor": "2",
            "record_count": 1,
            "open_now_count": 0,
            "open_now_license_types": [],
            "last_closed_on": "2011-05-31",
        },
    ]
    assert data["license_kinds"] == [kind("general_restaurant"), kind("beauty")]
