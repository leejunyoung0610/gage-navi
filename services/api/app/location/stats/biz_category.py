"""업종별 지표 (docs/10 §7.6, T-119 사전 등록). 순수 계산만 한다.

- 업종 = 원천 업태 이름(`biz_category`) 그대로. 합치지 않는다. 비어 있는 업태는 넣지 않는다
- 3년 내 폐업률: T-124 구별 지표 코호트(기본 설정 코호트 − `holds = false` 규모)를 업종으로 나눈다
- 절반이 닫기까지 기간: 같은 조건, 개업일 범위만 `[2005-01-01, 기준일]`. 영업 중 기록은 기준일에서
  관찰 중단. Kaplan–Meier 중앙값과 Brookmeyer–Crowley 구간(`survival.py`)
- 어떤 규모를 뺄지는 `holds`로만 정한다(규모 이름을 여기에 넣지 않는다)
- 순위·정렬 값은 만들지 않는다. 업종 목록은 이름의 코드 포인트 순이다(ADR-005)
"""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict

from app.location.stats.base_rate import Setting, build_cohort, cohort_to, wilson_ci
from app.location.stats.survival import kaplan_meier

_RATE = Decimal("0.0001")


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BizClosureRate(_Model):
    n: int
    events: int
    rate: Decimal | None  # n = 0이면 없다
    ci: tuple[Decimal, Decimal] | None
    opened_year_min: int | None
    opened_year_max: int | None


class BizSurvival(_Model):
    n: int
    events: int
    median_days: int | None  # 생존이 0.5 아래로 내려가지 않으면 없다
    ci_days: tuple[int | None, int | None]
    opened_year_min: int | None
    opened_year_max: int | None
    dropped_no_close_date: int
    dropped_negative: int


class BizCategoryStat(_Model):
    biz_category: str
    closure_rate: BizClosureRate
    survival: BizSurvival


class BizCategoriesOut(_Model):
    """모형 카드 `by_biz_category` (docs/10 §7.6)."""

    excluded_floor_scales: list[str]
    categories: list[BizCategoryStat]


def _q(value: Decimal) -> Decimal:
    return value.quantize(_RATE, rounding=ROUND_HALF_UP)


def _years(opened: "pd.Series[pd.Timestamp]") -> tuple[int | None, int | None]:
    if opened.empty:
        return None, None
    return int(opened.min().year), int(opened.max().year)


def _closure_rate(rows: pd.DataFrame) -> BizClosureRate:
    n = len(rows)
    low_year, high_year = _years(rows["opened_on"])
    if n == 0:
        return BizClosureRate(
            n=0, events=0, rate=None, ci=None, opened_year_min=None, opened_year_max=None
        )
    events = int(rows["event"].astype(int).sum())
    low, high = wilson_ci(events, n)
    return BizClosureRate(
        n=n,
        events=events,
        rate=_q(Decimal(events) / Decimal(n)),
        ci=(_q(low), _q(high)),
        opened_year_min=low_year,
        opened_year_max=high_year,
    )


def _survival(rows: pd.DataFrame) -> BizSurvival:
    usable = rows[rows["drop"] == ""]
    result = kaplan_meier(usable["time"].to_numpy(dtype=np.int64), usable["closed"].to_numpy(bool))
    low_year, high_year = _years(usable["opened_on"])
    return BizSurvival(
        n=result.n,
        events=result.events,
        median_days=result.median_days,
        ci_days=result.ci_days,
        opened_year_min=low_year,
        opened_year_max=high_year,
        dropped_no_close_date=int((rows["drop"] == "no_close_date").sum()),
        dropped_negative=int((rows["drop"] == "negative").sum()),
    )


def excluded_scales(holds: dict[str, bool]) -> list[str]:
    return [name for name, held in holds.items() if not held]


def rate_cohort(
    records: pd.DataFrame, as_of: date, scale: "pd.Series[str]", holds: dict[str, bool]
) -> pd.DataFrame:
    """T-124 구별 지표 코호트 그대로 (docs/10 §7.5)."""
    cohort = build_cohort(records, Setting(), cohort_to(as_of))
    return cohort[~scale[cohort.index].isin(excluded_scales(holds))]


def survival_cohort(
    records: pd.DataFrame, as_of: date, scale: "pd.Series[str]", holds: dict[str, bool]
) -> pd.DataFrame:
    """같은 조건, 개업일 `[2005-01-01, 기준일]`. 열 `time`(일)·`closed`·`drop`(뺀 이유)."""
    cohort = build_cohort(records, Setting(), as_of)
    cohort = cohort[~scale[cohort.index].isin(excluded_scales(holds))]
    closed = (records.loc[cohort.index, "status"] == "closed").to_numpy(bool)
    tenure = cohort["tenure_days"].to_numpy(dtype="float64")
    observed = (pd.Timestamp(as_of) - cohort["opened_on"]).dt.days.to_numpy(dtype="float64")
    time = np.where(closed, tenure, observed)
    drop = np.where(closed & np.isnan(tenure), "no_close_date", np.where(time < 0, "negative", ""))
    return cohort.assign(
        time=np.nan_to_num(time, nan=0.0).astype(np.int64), closed=closed, drop=drop
    )


def biz_category_stats(
    rates: pd.DataFrame, survival: pd.DataFrame, excluded: list[str]
) -> BizCategoriesOut:
    """`rates`는 `rate_cohort`, `survival`은 `survival_cohort`의 결과(짧은 기록 민감도는 여기서 행을
    빼고 넘긴다). 업종은 둘 중 하나에라도 있는 비어 있지 않은 업태 이름, 코드 포인트 순."""
    names = sorted(
        set(rates["biz_category"].dropna().astype(str))
        | set(survival["biz_category"].dropna().astype(str))
    )
    rate_groups = dict(tuple(rates.groupby("biz_category", sort=False)))
    survival_groups = dict(tuple(survival.groupby("biz_category", sort=False)))
    empty_rates, empty_survival = rates.iloc[0:0], survival.iloc[0:0]
    return BizCategoriesOut(
        excluded_floor_scales=excluded,
        categories=[
            BizCategoryStat(
                biz_category=name,
                closure_rate=_closure_rate(rate_groups.get(name, empty_rates)),
                survival=_survival(survival_groups.get(name, empty_survival)),
            )
            for name in names
        ],
    )
