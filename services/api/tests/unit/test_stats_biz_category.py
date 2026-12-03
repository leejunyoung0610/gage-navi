"""업종별 지표 (docs/10 §7.6, T-119) 계산. DB는 부르지 않는다. 값은 모두 가상 예시다."""

from datetime import date, timedelta
from decimal import Decimal

import pandas as pd

from app.location.stats.base_rate import wilson_ci
from app.location.stats.biz_category import (
    biz_category_stats,
    rate_cohort,
    survival_cohort,
)
from app.location.stats.card import compute, quantize
from app.location.stats.floor_scale import scale_at_open
from app.location.stats.survival import kaplan_meier
from tests.unit.test_stats_model import AS_OF, SIGUNGU, synthetic

ALL_HOLD = {"single": True, "small": True, "large": True}


def _record(
    i: int,
    biz: str | None,
    opened: date,
    closed: date | None,
    *,
    status: str | None = None,
    bulk: bool = False,
) -> dict[str, object]:
    return {
        "id": i,
        "license_type": "general_restaurant",
        "pnu": f"1144010700{i:09d}",  # 층마다 한 기록 → 모두 단독 규모
        "floor": "1",
        "status": status or ("closed" if closed else "open"),
        "opened_on": opened,
        "closed_on": closed,
        "bulk_closure": bulk,
        "stale_suspect": False,
        "stale_area_match": False,
        "no_fixed_place": False,
        "biz_category": biz,
        "area_m2": Decimal(30),
        "sigungu_code": "11440",
        "suppressed": False,
    }


def _stats(records: pd.DataFrame, holds: dict[str, bool] = ALL_HOLD):  # type: ignore[no-untyped-def]
    scale = scale_at_open(records, AS_OF)
    return biz_category_stats(
        rate_cohort(records, AS_OF, scale, holds),
        survival_cohort(records, AS_OF, scale, holds),
        [name for name, held in holds.items() if not held],
    )


def test_names_are_raw_values_in_code_point_order_without_null() -> None:
    d = date(2010, 1, 1)
    records = pd.DataFrame(
        [
            _record(1, "한식", d, None),
            _record(2, "기타", d, None),
            _record(3, "기타 휴게음식점", d, None),
            _record(4, None, d, None),  # 업태 빈 기록은 업종 목록에 없다
            _record(5, "까페", d, None),
        ]
    )
    out = _stats(records)
    assert [c.biz_category for c in out.categories] == ["기타", "기타 휴게음식점", "까페", "한식"]


def test_closure_rate_uses_t124_cohort_and_reports_opened_years() -> None:
    rows = []
    for i in range(10):  # 가상 예시: 2006·2012 개업, 4곳은 1년 안에 폐업
        opened = date(2006 if i < 5 else 2012, 3, 1)
        closed = opened + timedelta(days=365) if i < 4 else None
        rows.append(_record(i + 1, "분식", opened, closed))
    rows.append(_record(50, "분식", date(2004, 12, 31), None))  # 2005년 전 개업 → 코호트 밖
    rows.append(_record(51, "분식", date(2024, 1, 1), None))  # 3년을 못 지켜봄 → 폐업률 코호트 밖
    rows.append(_record(52, "분식", date(2010, 1, 1), date(2010, 5, 1), bulk=True))  # 급증일 폐업
    rows.append(_record(53, "편의점", date(2010, 1, 1), None))  # 기본 설정 코호트에서 뺀다
    out = _stats(pd.DataFrame(rows))
    names = [c.biz_category for c in out.categories]
    assert "편의점" not in names
    snack = next(c for c in out.categories if c.biz_category == "분식")
    rate = snack.closure_rate
    assert (rate.n, rate.events) == (10, 4)
    low, high = wilson_ci(4, 10)
    assert rate.ci == (quantize(low), quantize(high))
    assert rate.rate == Decimal("0.4000")
    assert (rate.opened_year_min, rate.opened_year_max) == (2006, 2012)
    # 생존 분석은 기준일까지 개업한 기록을 쓴다 (2024 개업 포함, 급증일·2005년 전은 뺀다)
    assert snack.survival.n == 11
    assert (snack.survival.opened_year_min, snack.survival.opened_year_max) == (2006, 2024)


def test_survival_censors_open_records_at_as_of_and_matches_kaplan_meier() -> None:
    opened = date(2010, 1, 1)
    rows = [
        _record(1, "일식", opened, opened + timedelta(days=100)),
        _record(2, "일식", opened, opened + timedelta(days=200)),
        _record(3, "일식", opened, None),  # 기준일에서 관찰 중단
        _record(4, "일식", opened, opened + timedelta(days=300)),
    ]
    out = _stats(pd.DataFrame(rows))
    survival = out.categories[0].survival
    expected = kaplan_meier([100, 200, (AS_OF - opened).days, 300], [True, True, False, True])
    assert survival.median_days == expected.median_days == 200
    assert survival.ci_days == expected.ci_days
    assert (survival.n, survival.events) == (4, 3)


def test_survival_drops_closed_without_date_and_negative_time() -> None:
    opened = date(2010, 1, 1)
    rows = [
        _record(1, "중국식", opened, opened + timedelta(days=10)),
        _record(2, "중국식", opened, None, status="closed"),  # 폐업일 없음
        _record(3, "중국식", opened, opened - timedelta(days=3)),  # 폐업일 < 개업일
    ]
    survival = _stats(pd.DataFrame(rows)).categories[0].survival
    assert survival.n == 1
    assert (survival.dropped_no_close_date, survival.dropped_negative) == (1, 1)


def test_not_reached_has_no_median() -> None:
    opened = date(2015, 1, 1)
    rows = [_record(i, "횟집", opened, None) for i in range(1, 5)]
    rows.append(_record(9, "횟집", opened, opened + timedelta(days=50)))
    survival = _stats(pd.DataFrame(rows)).categories[0].survival
    assert survival.median_days is None


def test_broken_scale_is_excluded_by_holds() -> None:
    records = synthetic(seed=3, effect=0.10, floors=400)
    scale = scale_at_open(records, AS_OF)
    every = _stats(records)
    single_broken = _stats(records, {"single": False, "small": True, "large": True})
    assert single_broken.excluded_floor_scales == ["single"]
    total = sum(c.closure_rate.n for c in every.categories)
    kept = sum(c.closure_rate.n for c in single_broken.categories)
    cohort = rate_cohort(records, AS_OF, scale, ALL_HOLD)
    assert kept == total - int((scale[cohort.index] == "single").sum())


def test_compute_adds_by_biz_category_with_same_exclusion_as_by_region() -> None:
    records = synthetic(seed=3, effect=0.10, floors=400)
    card = compute(records, AS_OF, SIGUNGU, sorted(SIGUNGU)).card
    assert card.by_biz_category is not None and card.by_region is not None
    assert card.by_biz_category.excluded_floor_scales == card.by_region.excluded_floor_scales
    assert sum(c.closure_rate.n for c in card.by_biz_category.categories) == card.by_region.seoul.n
    assert "편의점" not in {c.biz_category for c in card.by_biz_category.categories}
    assert compute(records, AS_OF, SIGUNGU).card.by_biz_category is None
