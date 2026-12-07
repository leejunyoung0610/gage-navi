"""GET /api/v1/stats/model-card 응답 형식 (T-034, docs/30). DB는 부르지 않는다.

값은 모두 가상 예시다.
"""

from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.address.search_match import MATCH, NO_RESULT, SEED, Outcome, summarize
from app.location.kind_out import base_rate_kinds_out
from app.location.kinds import FOOD3, registry
from app.location.stats import router as stats_router
from app.location.stats.card import compute
from app.location.stats.router import Coverage, RecordBreakdown, _coverage_kinds
from app.main import app
from tests.unit.test_search_match import RECORD
from tests.unit.test_stats_model import AS_OF, SIGUNGU, synthetic

URL = "/api/v1/stats/model-card"


@pytest.fixture(scope="module")
def card_payload() -> dict[str, Any]:
    card = compute(synthetic(seed=3, effect=0.10, floors=400), AS_OF, SIGUNGU).card
    return card.model_dump(mode="json", by_alias=True)


@pytest.fixture(scope="module")
def match_payload() -> dict[str, Any]:
    outcomes = [Outcome(RECORD, MATCH)] * 3 + [Outcome(RECORD, NO_RESULT)]
    payload = summarize(
        outcomes, measured_on=date(2026, 10, 14), seed=SEED, remeasure=False, population=4
    )
    return payload.model_dump(mode="json")


def _client(
    monkeypatch: pytest.MonkeyPatch, card: Any, match: Any, coverage: Coverage | None = None
) -> TestClient:
    async def read() -> tuple[Any, Any, Coverage | None]:
        return card, match, coverage

    monkeypatch.setattr(stats_router, "_read", read)
    return TestClient(app)


def test_returns_card_and_search_match(
    monkeypatch: pytest.MonkeyPatch, card_payload: dict[str, Any], match_payload: dict[str, Any]
) -> None:
    client = _client(monkeypatch, ("2026.10.1", card_payload), match_payload)
    response = client.get(URL)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=300"
    body = response.json()
    assert set(body) == {"data", "meta"} and body["meta"]["request_id"]
    data = body["data"]
    assert data["method_version"] == "2026.10.1"
    assert data["model_card"] == card_payload  # 저장된 payload 그대로 (docs/10 §7.3)
    assert "or" in data["model_card"]["by_sigungu"][0]  # 별칭 그대로
    assert data["model_card"]["out_of_time"]["auc_with_prior"] > 0
    assert data["search_match"] == match_payload
    assert data["search_match"]["judged"] == {
        "matched": 3,
        "rate": "0.7500",
        "ci": data["search_match"]["judged"]["ci"],
    }


def test_nulls_when_nothing_computed(monkeypatch: pytest.MonkeyPatch) -> None:
    response = _client(monkeypatch, None, None).get(URL)
    assert response.status_code == 200
    data = response.json()["data"]
    # 업종 이름은 DB가 아니라 등록표에서 만들므로 카드가 없어도 준다 (T-132)
    kinds = data.pop("base_rate_kinds")
    assert [kind["code"] for kind in kinds] == list(registry().members(FOOD3))
    assert data == {
        "method_version": None,
        "model_card": None,
        "search_match": None,
        "coverage": None,
    }


def test_base_rate_kinds_name_the_card_license_type_rows(
    monkeypatch: pytest.MonkeyPatch, card_payload: dict[str, Any]
) -> None:
    """방법론 "인허가 종류별" 표의 행 순서·이름 (docs/30 `base_rate_kinds`, T-132).

    카드의 종류별 결과 키와 같은 종류·같은 순서이고, 표의 행 이름(`name`)은 T-132 전 웹 문구
    그대로다.
    """
    data = _client(monkeypatch, ("2026.10.1", card_payload), None).get(URL).json()["data"]
    kinds = data["base_rate_kinds"]
    assert [kind["code"] for kind in kinds] == list(
        data["model_card"]["sensitivity"]["license_type"]
    )
    assert [kind["name"] for kind in kinds] == ["일반음식점", "휴게음식점", "제과점영업"]
    food = registry().group("food")
    group = {"code": "food", "name": food.name, "shape": food.shape}
    assert kinds[2] == {"code": "bakery", "name": "제과점영업", "label": "제과점", "group": group}


def test_invalid_stored_payload_is_503(
    monkeypatch: pytest.MonkeyPatch, match_payload: dict[str, Any]
) -> None:
    response = _client(monkeypatch, ("2026.10.1", {"data": {}}), match_payload).get(URL)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"


def test_db_error_is_503(monkeypatch: pytest.MonkeyPatch) -> None:
    async def broken() -> tuple[Any, Any, Any]:
        raise OSError("가상 연결 오류")

    monkeypatch.setattr(stats_router, "_read", broken)
    response = TestClient(app).get(URL)
    assert response.status_code == 503


def test_returns_coverage(monkeypatch: pytest.MonkeyPatch) -> None:
    """홈의 데이터 규모 (docs/30 `coverage`, T-107). 값은 가상 예시."""
    breakdown = RecordBreakdown(
        total=16, without_pnu=2, no_fixed_place=2, without_pnu_and_no_fixed_place=1, suppressed=1
    )
    coverage = Coverage(
        record_count=12,
        parcel_count=3,
        data_as_of=date(2026, 10, 7),
        record_breakdown=breakdown,
        license_kinds=_coverage_kinds(["bakery"]),
    )
    data = _client(monkeypatch, None, None, coverage).get(URL).json()["data"]
    food = registry().group("food")
    assert data["coverage"] == {
        "record_count": 12,
        "parcel_count": 3,
        "data_as_of": "2026-10-07",
        "record_breakdown": {
            "total": 16,
            "without_pnu": 2,
            "no_fixed_place": 2,
            "without_pnu_and_no_fixed_place": 1,
            "suppressed": 1,
        },
        "license_kinds": [
            {
                "code": "bakery",
                "name": "제과점영업",
                "label": "제과점",
                "group": {"code": "food", "name": food.name, "shape": food.shape},
            }
        ],
    }


def test_coverage_kinds_follow_the_registry_and_drop_unknown_codes(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """`coverage.license_kinds` (docs/30, T-111): DB에서 찾은 종류를 등록표 순서로, 등록표에 없는
    종류는 이름을 지어내지 않고 뺀다(장소 응답과 같은 규칙). 코드는 가상 예시 하나 + 등록표 값."""
    codes = registry().active_codes()
    kinds = _coverage_kinds(["virtual_unregistered", *reversed(codes)])
    assert [kind.code for kind in kinds] == list(codes)
    assert "virtual_unregistered" in caplog.text
    assert _coverage_kinds([]) == []


def test_floor_base_rate_kinds_equal_the_model_card_ones() -> None:
    """층 응답 `base_rate_kinds`(T-111)는 모형 카드 응답 `base_rate_kinds`와 같은 값이다(docs/30).

    하나는 등록표 food3 구성원, 하나는 카드의 종류별 결과 키(사전 등록)에서 만든다.
    """
    assert base_rate_kinds_out() == stats_router.base_rate_kinds()
