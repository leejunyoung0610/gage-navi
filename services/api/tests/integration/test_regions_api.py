"""`/stats/regions`의 셈 3개 SQL (docs/10 §7.5, T-124). 업소·날짜·코드 이름은 모두 가상 예시다.

3년 내 폐업률은 모형 카드에서 읽으므로 계산은 단위 테스트(test_stats_region.py)가 본다.
여기서는 이력에 보이는 기록 `H`·달 창·급증일 폐업·구 합을 DB로 확인한다.
"""

import asyncio
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.ratelimit import lookup_limiter
from app.location.places import queries
from app.location.stats import regions_router
from app.main import app

URL = "/api/v1/stats/regions?level=sigungu&parent=11"
A, B = "11215", "11440"
PA, PB = f"{A}10700100470001", f"{B}10100100010000"

# (id, 상태, 개업일, 폐업일, pnu, 층, 급증일, 미갱신 의심, 고정 자리 없음)
# 기준일 2026-10-07, 창 9월
RECORDS = [
    (1, "open", "2026-09-01", None, PA, "1", False, False, False),  # 9월 1일 개업 (창 시작)
    (2, "open", "2026-09-30", None, PA, None, False, True, False),  # 9월 30일 개업·층 미상·미갱신
    (3, "open", "2026-10-01", None, PA, "2", False, False, False),  # 10월 개업 (창 밖)
    (4, "closed", "2010-01-01", "2026-09-15", PA, "1", False, False, False),  # 9월 폐업
    (5, "closed", "2010-01-01", "2026-09-20", PA, "1", True, False, False),  # 9월 급증일 폐업
    (6, "closed", "2010-01-01", "2026-08-31", PB, "1", False, False, False),  # 8월 폐업 (창 밖)
    (7, "closed", "2010-01-01", "2026-09-30", PB, "B1", False, False, False),  # 9월 30일 폐업
    (8, "open", "2026-09-10", None, PB, "1", False, False, True),  # 고정 자리 없음 → 세지 않음
    (9, "open", "2026-09-10", None, None, None, False, False, False),  # 필지 없음 → 세지 않음
    (10, "open", "2026-09-11", None, PB, "1", False, False, False),  # 숨김 → 세지 않음
]
SUPPRESSED = [10]


def _seed() -> list[str]:
    statements = [
        "TRUNCATE license_record, data_snapshot, legal_dong, record_suppression, model_card "
        "CASCADE",
        "INSERT INTO legal_dong (code, sido, sigungu, eupmyeondong, full_name, abolished) VALUES "
        "('1100000000', '서울특별시', NULL, NULL, '서울특별시', false), "
        f"('{A}10700', '서울특별시', '가상구가', '가상동', '서울특별시 가상구가 가상동', false), "
        f"('{B}10100', '서울특별시', '가상구나', '가상동', '서울특별시 가상구나 가상동', false), "
        "('1199910100', '서울특별시', '없어진구', '가상동', '서울특별시 없어진구 가상동', true), "
        "('2611010100', '부산광역시', '가상구다', '가상동', '부산광역시 가상구다 가상동', false)",
        "INSERT INTO data_snapshot (source, license_type, row_count, status, source_updated_max) "
        "VALUES ('license_file', 'general_restaurant', 1, 'validated', '2026-10-07 22:47:53+09')",
    ]
    for rid, status, opened, closed, pnu, floor, bulk, stale, mobile in RECORDS:
        values = ", ".join(
            [
                str(rid),
                "'general_restaurant'",
                f"'M{rid}'",
                "'3040000'",
                f"'가상업소 {rid}'",
                "'한식'",
                f"'{status}'",
                f"'{status}'",
                f"'{opened}'",
                "NULL" if closed is None else f"'{closed}'",
                "NULL" if pnu is None else f"'{pnu}'",
                "NULL" if floor is None else f"'{floor}'",
                str(bulk).lower(),
                str(stale).lower(),
                str(mobile).lower(),
                "'v'",
            ]
        )
        statements.append(
            "INSERT INTO license_record (id, license_type, mgmt_no, jurisdiction_code, name, "
            "biz_category, status, status_raw, opened_on, closed_on, pnu, floor, "
            f"bulk_closure, stale_suspect, no_fixed_place, parse_version) VALUES ({values})"
        )
    statements += [
        f"INSERT INTO record_suppression (record_id, reason) VALUES ({rid}, '가상 사유')"
        for rid in SUPPRESSED
    ]
    return statements


@pytest.fixture
def api(migrated_db_url: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    async def seed() -> None:
        engine = create_async_engine(migrated_db_url, poolclass=NullPool)
        try:
            async with engine.begin() as conn:
                for statement in _seed():
                    await conn.execute(text(statement))
        finally:
            await engine.dispose()

    asyncio.run(seed())
    engine = create_async_engine(migrated_db_url, poolclass=NullPool)
    monkeypatch.setattr(regions_router, "get_engine", lambda: engine)
    monkeypatch.setattr(queries, "get_engine", lambda: engine)
    lookup_limiter.reset()
    with TestClient(app) as client:
        yield client
    lookup_limiter.reset()


def test_counts_visible_records_in_previous_month(api: TestClient) -> None:
    response = api.get(URL)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["count_basis"] == {"data_as_of": "2026-10-07", "month": "2026-09"}
    assert data["closure_rate_basis"] is None  # 모형 카드 없음
    # 폐지된 구·서울 밖·시도 행은 목록에 없다
    assert [(r["code"], r["name"]) for r in data["regions"]] == [(A, "가상구가"), (B, "가상구나")]
    a, b = (r["counts"] for r in data["regions"])
    # A: 1·2·3(영업 중), 4·5(폐업). 미갱신 의심(2)도 영업 중으로 센다 — 층 화면과 같다
    assert a == {
        "records": 5,
        "open_now": 3,
        "opened_in_month": 2,
        "closed_in_month": 1,
        "closed_bulk_excluded": 1,
    }
    # B: 6·7만 (8 고정 자리 없음, 10 숨김)
    assert b == {
        "records": 2,
        "open_now": 0,
        "opened_in_month": 0,
        "closed_in_month": 1,
        "closed_bulk_excluded": 0,
    }
    seoul = data["seoul"]["counts"]
    assert seoul == {key: a[key] + b[key] for key in a}  # 구 합 = 서울
