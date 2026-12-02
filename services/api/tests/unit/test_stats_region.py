"""구별 지표 (docs/10 §7.5, T-124) 계산과 `/stats/regions` 응답 형식. DB는 부르지 않는다.

기록·코드 이름·값은 모두 가상 예시다.
"""

from datetime import date
from decimal import Decimal
from typing import Any

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.location.stats import regions_router
from app.location.stats.base_rate import MIN_DISPLAY_N, wilson_ci
from app.location.stats.card import compute, quantize
from app.location.stats.region import band_of, previous_month, region_rates
from app.location.stats.regions_router import Snapshot
from app.main import app
from tests.unit.test_stats_model import AS_OF, SIGUNGU, synthetic

URL = "/api/v1/stats/regions?level=sigungu&parent=11"
A, B, C = "11110", "11140", "11170"  # 가상 예시 구 코드


def _cohort(rows: list[tuple[str, bool, str]]) -> tuple[pd.DataFrame, "pd.Series[str]"]:
    """(구 코드, 3년 내 폐업, 규모) → 코호트와 규모."""
    frame = pd.DataFrame(
        {
            "pnu": [f"{code}10100{i:09d}" for i, (code, _, _) in enumerate(rows)],
            "event": [event for _, event, _ in rows],
        },
        index=range(100, 100 + len(rows)),
    )
    scale = pd.Series([s for _, _, s in rows], index=frame.index, dtype=object)
    return frame, scale


ALL_HOLD = {"single": True, "small": True, "large": True}


# --- 3년 내 폐업률 -----------------------------------------------------------------------


def test_scales_with_holds_false_are_excluded_by_holds_not_by_name() -> None:
    rows = [(A, True, "single"), (A, False, "small"), (A, True, "large"), (B, False, "large")]
    cohort, scale = _cohort(rows)
    out = region_rates(cohort, scale, {"single": True, "small": True, "large": False}, [A, B])
    assert out.excluded_floor_scales == ["large"]
    assert out.seoul.n == 2 and out.seoul.events == 1
    # 다른 규모가 깨지면 그 규모가 빠진다 (이름이 아니라 holds로 정한다)
    out = region_rates(cohort, scale, {"single": True, "small": False, "large": True}, [A, B])
    assert out.excluded_floor_scales == ["small"]
    assert out.seoul.n == 3 and out.seoul.events == 2
    out = region_rates(cohort, scale, ALL_HOLD, [A, B])
    assert out.excluded_floor_scales == [] and out.seoul.n == 4


def test_sigungu_n_sums_to_seoul_and_wilson_matches() -> None:
    rows = [(A, i % 3 == 0, "single") for i in range(250)]
    rows += [(B, i % 2 == 0, "small") for i in range(300)]
    rows += [(C, True, "single") for _ in range(10)]
    cohort, scale = _cohort(rows)
    out = region_rates(cohort, scale, ALL_HOLD, [C, A, B, "11200"])
    assert [row.code for row in out.sigungu] == sorted([A, B, C, "11200"])  # 코드 순, 순위 없음
    assert sum(row.n for row in out.sigungu) == out.seoul.n == len(rows)
    assert sum(row.events for row in out.sigungu) == out.seoul.events
    for row in out.sigungu:
        if row.n:
            low, high = wilson_ci(row.events, row.n)
            assert row.ci == (quantize(low), quantize(high))
            assert row.rate == quantize(Decimal(row.events) / Decimal(row.n))
    empty = next(row for row in out.sigungu if row.code == "11200")
    assert (empty.n, empty.rate, empty.ci, empty.band) == (0, None, None, None)
    small = next(row for row in out.sigungu if row.code == C)
    assert small.band is None and small.rate is not None  # 카드에는 싣고 API가 숨긴다


def test_band_compares_interval_with_seoul_rate_of_same_definition() -> None:
    low, high = wilson_ci(100, 400)
    assert band_of(100, 400, high + Decimal("0.0001")) == "lower"
    assert band_of(100, 400, low - Decimal("0.0001")) == "higher"
    assert band_of(100, 400, Decimal("0.25")) == "similar"
    assert band_of(100, 400, high) == "similar"  # 경계는 비슷함
    assert band_of(100, 400, low) == "similar"


def test_band_needs_200() -> None:
    assert band_of(0, MIN_DISPLAY_N - 1, Decimal("0.9")) is None
    assert band_of(0, MIN_DISPLAY_N, Decimal("0.9")) == "lower"


def test_seoul_reference_excludes_broken_scale() -> None:
    """색 구간의 서울 값은 같은 규모 제외를 거친 값이다(대형 포함 서울 값이 아니다)."""
    rows = [(A, i < 60, "single") for i in range(200)]  # 30%
    rows += [(B, i < 60, "single") for i in range(200)]  # 30%
    rows += [(B, True, "large") for _ in range(400)]  # 빠질 규모: 모두 폐업
    cohort, scale = _cohort(rows)
    out = region_rates(cohort, scale, {"single": True, "small": True, "large": False}, [A, B])
    assert out.seoul.rate == Decimal("0.3000")
    assert {row.code: row.band for row in out.sigungu} == {A: "similar", B: "similar"}


def test_compute_adds_by_region_from_floor_scale_holds() -> None:
    records = synthetic(seed=3, effect=0.10, floors=400)
    card = compute(records, AS_OF, SIGUNGU, sorted(SIGUNGU)).card
    assert card.by_region is not None and card.by_floor_scale is not None
    broken = [name for name, scale in card.by_floor_scale if not scale.holds]
    assert card.by_region.excluded_floor_scales == broken
    kept = sum(scale.n for name, scale in card.by_floor_scale if scale.holds)
    assert card.by_region.seoul.n == kept
    assert sum(row.n for row in card.by_region.sigungu) == kept
    # 구 목록이 없으면 계산하지 않는다
    assert compute(records, AS_OF, SIGUNGU).card.by_region is None


# --- 달 창 ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("as_of", "first", "last"),
    [
        (date(2026, 10, 7), date(2026, 9, 1), date(2026, 9, 30)),
        (date(2026, 10, 31), date(2026, 9, 1), date(2026, 9, 30)),  # 말일이어도 앞 달
        (date(2026, 10, 1), date(2026, 9, 1), date(2026, 9, 30)),
        (date(2026, 1, 15), date(2025, 12, 1), date(2025, 12, 31)),
        (date(2024, 3, 1), date(2024, 2, 1), date(2024, 2, 29)),
    ],
)
def test_previous_calendar_month(as_of: date, first: date, last: date) -> None:
    assert previous_month(as_of) == (first, last)


# --- API ------------------------------------------------------------------------------------


def _card(n_a: int, n_b: int) -> tuple[str, Any]:
    rows = [(A, i % 4 == 0, "single") for i in range(n_a)]
    rows += [(B, i % 2 == 0, "single") for i in range(n_b)]
    rows += [(B, True, "large") for _ in range(50)]
    cohort, scale = _cohort(rows)
    card = compute(synthetic(seed=3, effect=0.10, floors=200), AS_OF, SIGUNGU).card
    region = region_rates(cohort, scale, {"single": True, "small": True, "large": False}, [A, B])
    payload = card.model_copy(update={"by_region": region}).model_dump(mode="json", by_alias=True)
    return "2026.10.1", payload


COUNTS = [(A, 30, 10, 3, 2, 1), (B, 20, 5, 1, 1, 0)]
NAMES = [(B, "가상구나"), (A, "가상구가")]


def _client(monkeypatch: pytest.MonkeyPatch, snapshot: Snapshot) -> TestClient:
    async def read() -> Snapshot:
        return snapshot

    monkeypatch.setattr(regions_router, "_read", read)
    return TestClient(app)


def test_regions_response(monkeypatch: pytest.MonkeyPatch) -> None:
    snapshot = Snapshot(_card(MIN_DISPLAY_N - 1, MIN_DISPLAY_N), NAMES, AS_OF, COUNTS)
    response = _client(monkeypatch, snapshot).get(URL)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=300"
    data = response.json()["data"]
    assert data["evidence_key"] == "docs/10 §7.5" and data["method_version"] == "2026.10.1"
    assert data["closure_rate_basis"]["excluded_floor_scales"] == ["large"]
    assert data["closure_rate_basis"]["min_n"] == 200
    assert data["count_basis"] == {"data_as_of": "2026-10-07", "month": "2026-09"}
    assert [r["code"] for r in data["regions"]] == [A, B]
    a, b = data["regions"]
    # 199·200 경계: 199는 값 대신 "표본 부족"
    assert a["closure_rate"] == {
        "status": "insufficient_sample",
        "n": 199,
        "rate": None,
        "ci": None,
        "band": None,
    }
    assert b["closure_rate"]["status"] == "ok" and b["closure_rate"]["n"] == 200
    assert b["closure_rate"]["rate"] == "0.5000" and b["closure_rate"]["band"] is not None
    seoul = data["seoul"]
    assert seoul["closure_rate"]["n"] == 399 and seoul["closure_rate"]["band"] is None
    # 셈 3개: 구 합 = 서울 값, 표본 하한을 적용하지 않는다
    for key in ("records", "open_now", "opened_in_month", "closed_in_month"):
        assert seoul["counts"][key] == a["counts"][key] + b["counts"][key]
    assert seoul["counts"]["closed_bulk_excluded"] == 1


def test_no_rank_or_score_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    snapshot = Snapshot(_card(300, 300), NAMES, AS_OF, COUNTS)
    body = _client(monkeypatch, snapshot).get(URL).text.lower()
    for word in ("rank", "score", "risk", "order", "percentile"):
        assert word not in body


def test_nulls_without_card_or_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    data = _client(monkeypatch, Snapshot(None, NAMES, None, [])).get(URL).json()["data"]
    assert data["closure_rate_basis"] is None and data["count_basis"] is None
    assert data["seoul"]["closure_rate"] is None and data["seoul"]["counts"] is None
    assert all(r["closure_rate"] is None and r["counts"] is None for r in data["regions"])


def test_card_without_by_region_gives_null_rates(monkeypatch: pytest.MonkeyPatch) -> None:
    card = compute(synthetic(seed=3, effect=0.10, floors=200), AS_OF, SIGUNGU).card
    payload = ("2026.10.1", card.model_dump(mode="json", by_alias=True))
    data = _client(monkeypatch, Snapshot(payload, NAMES, AS_OF, [])).get(URL).json()["data"]
    assert data["closure_rate_basis"] is None
    assert data["regions"][0]["counts"]["records"] == 0  # 기록이 없는 구는 0


@pytest.mark.parametrize(
    ("query", "fields"),
    [
        ("level=sido&parent=11", {"level": "unsupported_value"}),
        ("level=sigungu&parent=26", {"parent": "unsupported_value"}),
        ("level=dong&parent=00", {"level": "unsupported_value", "parent": "unsupported_value"}),
    ],
)
def test_unsupported_level_or_parent_is_422(
    monkeypatch: pytest.MonkeyPatch, query: str, fields: dict[str, str]
) -> None:
    response = _client(monkeypatch, Snapshot(None, [], None, [])).get(
        f"/api/v1/stats/regions?{query}"
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR" and error["details"]["fields"] == fields


def test_missing_query_is_422(monkeypatch: pytest.MonkeyPatch) -> None:
    response = _client(monkeypatch, Snapshot(None, [], None, [])).get("/api/v1/stats/regions")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_db_error_is_503(monkeypatch: pytest.MonkeyPatch) -> None:
    async def broken() -> Snapshot:
        raise OSError("가상 장애")

    monkeypatch.setattr(regions_router, "_read", broken)
    response = TestClient(app).get(URL)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"
