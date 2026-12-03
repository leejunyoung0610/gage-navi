"""`/stats/biz-categories` 응답 (docs/30 §2, docs/10 §7.6, T-119). DB는 부르지 않는다.

업태 이름·구 코드·값은 모두 가상 예시다.
"""

from datetime import date, timedelta
from typing import Any

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.location.stats import biz_router
from app.location.stats.base_rate import MIN_DISPLAY_N
from app.location.stats.biz_category import biz_category_stats
from app.location.stats.biz_router import Snapshot, chip_order, is_other
from app.location.stats.card import compute
from app.main import app
from tests.unit.test_stats_model import AS_OF, SIGUNGU, synthetic

URL = "/api/v1/stats/biz-categories?parent=11"
A, B = "11110", "11140"  # 가상 예시 구 코드


def _rate_rows(name: str, n: int, events: int, year: int = 2010) -> list[dict[str, object]]:
    opened = pd.Timestamp(date(year, 1, 1))
    return [{"biz_category": name, "opened_on": opened, "event": i < events} for i in range(n)]


def _survival_rows(name: str, n: int, closed: int) -> list[dict[str, object]]:
    opened = pd.Timestamp(date(2010, 1, 1))
    return [
        {
            "biz_category": name,
            "opened_on": opened,
            "time": 100 + i,
            "closed": i < closed,
            "drop": "",
        }
        for i in range(n)
    ]


def _card() -> tuple[str, Any]:
    """가상 예시 업종: 가(n 199), 나(n 200), 다(절반이 닫히지 않음), 기타."""
    rates = pd.DataFrame(
        _rate_rows("가업종", MIN_DISPLAY_N - 1, 50)
        + _rate_rows("나업종", MIN_DISPLAY_N, 100, 2012)
        + _rate_rows("다업종", 300, 30)
        + _rate_rows("기타", 300, 90)
    )
    survival = pd.DataFrame(
        _survival_rows("가업종", MIN_DISPLAY_N - 1, 150)
        + _survival_rows("나업종", MIN_DISPLAY_N, 150)
        + _survival_rows("다업종", 300, 30)
        + _survival_rows("기타", 300, 200)
    )
    stats = biz_category_stats(rates, survival, ["large"])
    card = compute(synthetic(seed=3, effect=0.10, floors=200), AS_OF, SIGUNGU).card
    payload = card.model_copy(update={"by_biz_category": stats})
    return "2026.10.1", payload.model_dump(mode="json", by_alias=True)


# (업태, 구, 기록, 영업 중, 최근 10년 개업)
COUNTS = [
    ("가업종", A, 500, 300, 100),
    ("가업종", B, 100, 50, 20),
    ("나업종", A, 400, 10, 2),  # 최근 10년 2/400 = 0.5% → 각주
    ("다업종", B, 300, 100, 60),
    ("기타", A, 900, 900, 500),  # 영업 중이 가장 많아도 상위 칩에 없다
    ("편의점", A, 50, 40, 30),
    ("라업종", B, 10, 5, 5),
    ("마업종", A, 10, 5, 5),
    ("바업종", B, 10, 5, 5),
    ("기타 가상", A, 800, 800, 400),  # "기타 "로 시작 → 상위 칩에 없다
]


def _client(monkeypatch: pytest.MonkeyPatch, snapshot: Snapshot) -> TestClient:
    async def read() -> Snapshot:
        return snapshot

    monkeypatch.setattr(biz_router, "_read", read)
    return TestClient(app)


def _data(monkeypatch: pytest.MonkeyPatch, snapshot: Snapshot) -> dict[str, Any]:
    response = _client(monkeypatch, snapshot).get(URL)
    assert response.status_code == 200
    data: dict[str, Any] = response.json()["data"]
    return data


def test_chip_order_by_open_count_other_excluded_rest_by_name() -> None:
    open_seoul = {
        "기타": 999,
        "기타 휴게음식점": 998,  # "기타 "로 시작 → 원천 분류상 기타
        "기타휴게": 60,  # 공백 없이 붙은 이름은 규칙 밖 (가상 예시)
        "다": 50,
        "가": 50,
        "나": 40,
        "라": 30,
        "마": 20,
        "바": 10,
    }
    featured, rest = chip_order(open_seoul, sorted(open_seoul))
    assert featured == ["기타휴게", "가", "다", "나", "라"]  # 같은 수는 이름순, 기타 없음
    assert rest == ["기타", "기타 휴게음식점", "마", "바"]


def test_is_other_rule() -> None:
    assert is_other("기타") and is_other("기타 휴게음식점")
    assert not is_other("기타휴게") and not is_other("한식") and not is_other("가상 기타")


def test_response(monkeypatch: pytest.MonkeyPatch) -> None:
    data = _data(monkeypatch, Snapshot(_card(), [A, B], AS_OF, COUNTS))
    assert data["evidence_key"] == "docs/10 §7.6"
    assert data["rate_basis"]["excluded_floor_scales"] == ["large"]
    assert data["rate_basis"]["survival_cohort_to"] == "2026-10-07"
    assert data["count_basis"] == {
        "data_as_of": "2026-10-07",
        "recent_from": (AS_OF - timedelta(days=3652)).isoformat(),
    }
    names = [c["name"] for c in data["categories"]]
    featured = [c["name"] for c in data["categories"] if c["featured"]]
    assert featured == ["가업종", "다업종", "편의점", "나업종", "라업종"]
    assert names[5:] == sorted(names[5:]) == ["기타", "기타 가상", "마업종", "바업종"]
    by = {c["name"]: c for c in data["categories"]}
    assert by["기타"]["is_other"] and not by["기타"]["featured"]
    assert by["기타 가상"]["is_other"] and not by["기타 가상"]["featured"]
    # 199·200 경계
    assert by["가업종"]["closure_rate"]["status"] == "insufficient_sample"
    assert by["가업종"]["closure_rate"]["rate"] is None
    assert by["가업종"]["survival"]["status"] == "insufficient_sample"
    ok = by["나업종"]["closure_rate"]
    assert ok["status"] == "ok" and ok["n"] == 200 and ok["rate"] == "0.5000"
    assert (ok["opened_year_min"], ok["opened_year_max"]) == (2012, 2012)
    assert by["나업종"]["survival"]["status"] == "ok"
    assert by["나업종"]["survival"]["median_days"] is not None
    assert by["다업종"]["survival"]["status"] == "not_reached"
    assert by["다업종"]["survival"]["median_days"] is None
    assert by["다업종"]["survival"]["opened_year_min"] == 2010
    for key in ("closure_rate", "survival"):
        assert by["편의점"][key]["status"] == "excluded_from_base_rate"
    assert by["라업종"]["closure_rate"] == {
        "status": "insufficient_sample",
        "n": 0,
        "rate": None,
        "ci": None,
        "opened_year_min": None,
        "opened_year_max": None,
    }
    assert by["나업종"]["rare_recent"] is True and by["가업종"]["rare_recent"] is False


def test_region_open_counts_sum_to_seoul(monkeypatch: pytest.MonkeyPatch) -> None:
    data = _data(monkeypatch, Snapshot(_card(), [A, B], AS_OF, COUNTS))
    for category in data["categories"]:
        open_now = category["open_now"]
        assert list(open_now["by_region"]) == [A, B]  # 모든 구, 0 포함
        assert sum(open_now["by_region"].values()) == open_now["seoul"]
    by = {c["name"]: c for c in data["categories"]}
    assert by["가업종"]["open_now"] == {"seoul": 350, "by_region": {A: 300, B: 50}}
    assert by["다업종"]["open_now"]["by_region"][A] == 0


def test_no_rank_score_or_density_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    body = _client(monkeypatch, Snapshot(_card(), [A, B], AS_OF, COUNTS)).get(URL).text.lower()
    for word in ("rank", "score", "risk", "order", "percentile", "density", "share"):
        assert word not in body


def test_nulls_without_card_or_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    data = _data(monkeypatch, Snapshot(None, [A, B], None, []))
    assert data["rate_basis"] is None and data["count_basis"] is None
    assert data["categories"] == []
    data = _data(monkeypatch, Snapshot(None, [A, B], AS_OF, COUNTS))
    assert all(c["closure_rate"] is None and c["survival"] is None for c in data["categories"])
    data = _data(monkeypatch, Snapshot(_card(), [A, B], None, []))
    assert data["count_basis"] is None
    assert all(not c["featured"] and c["open_now"] is None for c in data["categories"])


def test_unsupported_parent_is_422(monkeypatch: pytest.MonkeyPatch) -> None:
    response = _client(monkeypatch, Snapshot(None, [], None, [])).get(
        "/api/v1/stats/biz-categories?parent=26"
    )
    assert response.status_code == 422
    assert response.json()["error"]["details"]["fields"] == {"parent": "unsupported_value"}
    response = _client(monkeypatch, Snapshot(None, [], None, [])).get(
        "/api/v1/stats/biz-categories"
    )
    assert response.status_code == 422


def test_db_error_is_503(monkeypatch: pytest.MonkeyPatch) -> None:
    async def broken() -> Snapshot:
        raise OSError("가상 장애")

    monkeypatch.setattr(biz_router, "_read", broken)
    response = TestClient(app).get(URL)
    assert response.status_code == 503
    assert response.headers.get("cache-control") != "public, max-age=300"
