"""구별 지표 (docs/10 §7.5, T-124 사전 등록). 순수 계산만 한다.

- 3년 내 폐업률: 기본 설정 코호트에서 판정이 깨진(`holds = false`) 층 규모의 기록을 빼고
  구별로 센다.
  어떤 규모를 뺄지는 `holds`로만 정한다(규모 이름을 여기에 넣지 않는다)
- 지도 색 구간: 구의 Wilson 95% 구간과 **같은 정의로 센 서울 p̂** 비교 3단계
- 셈 3개(기록 수·지금 영업 중·기준일 전 한 달 개업·폐업)의 달 창
"""

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict

from app.location.stats.base_rate import MIN_DISPLAY_N, wilson_ci

Band = Literal["lower", "similar", "higher"]
SIGUNGU_DIGITS = 5  # 구 = PNU 앞 5자리
_RATE = Decimal("0.0001")


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RegionRate(_Model):
    n: int
    events: int
    rate: Decimal | None  # n = 0이면 없다
    ci: tuple[Decimal, Decimal] | None


class SigunguRate(RegionRate):
    code: str
    band: Band | None  # n < 200이면 없다


class RegionRatesOut(_Model):
    """모형 카드 `by_region` (docs/10 §7.5)."""

    excluded_floor_scales: list[str]
    seoul: RegionRate
    sigungu: list[SigunguRate]


def _q(value: Decimal) -> Decimal:
    return value.quantize(_RATE, rounding=ROUND_HALF_UP)


def band_of(events: int, n: int, seoul_rate: Decimal) -> Band | None:
    """구 값의 색 구간. 반올림 전 값으로 비교하고, 경계(구간 끝 = 서울 p̂)는 `similar`."""
    if n < MIN_DISPLAY_N:
        return None
    low, high = wilson_ci(events, n)
    if high < seoul_rate:
        return "lower"
    if low > seoul_rate:
        return "higher"
    return "similar"


def _rate(events: int, n: int) -> RegionRate:
    if n == 0:
        return RegionRate(n=0, events=0, rate=None, ci=None)
    low, high = wilson_ci(events, n)
    return RegionRate(
        n=n, events=events, rate=_q(Decimal(events) / Decimal(n)), ci=(_q(low), _q(high))
    )


def region_rates(
    cohort: pd.DataFrame,
    scale: "pd.Series[str]",
    holds: dict[str, bool],
    codes: list[str],
) -> RegionRatesOut:
    """`cohort`는 기본 설정 코호트(`pnu`·`event` 열), `scale`은 기록별 층 규모(개업일까지의 이력),
    `holds`는 규모별 판정, `codes`는 구 목록."""
    excluded = [name for name, held in holds.items() if not held]
    kept = cohort[~scale[cohort.index].isin(excluded)]
    events = kept["event"].astype(int)
    total_n, total_events = len(kept), int(events.sum())
    region = kept["pnu"].astype(str).str[:SIGUNGU_DIGITS]
    grouped = events.groupby(region)
    sizes, sums = grouped.size(), grouped.sum()
    seoul_rate = Decimal(total_events) / Decimal(total_n) if total_n else None
    rows = []
    for code in sorted(codes):
        n = int(sizes.get(code, 0))
        closed = int(sums.get(code, 0))
        base = _rate(closed, n)
        band = None if seoul_rate is None else band_of(closed, n, seoul_rate)
        rows.append(SigunguRate(**base.model_dump(), code=code, band=band))
    return RegionRatesOut(
        excluded_floor_scales=excluded, seoul=_rate(total_events, total_n), sigungu=rows
    )


def previous_month(as_of: date) -> tuple[date, date]:
    """기준일이 속한 달의 바로 앞 달력 한 달 (1일, 말일). 기준일이 말일이어도 앞 달이다."""
    last = as_of.replace(day=1) - timedelta(days=1)
    return last.replace(day=1), last
