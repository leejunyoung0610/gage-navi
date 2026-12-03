"""Kaplan–Meier 생존 함수, 중앙값, Brookmeyer–Crowley 95% 구간 (docs/10 §7.6, T-119 사전 등록).

순수 계산만 한다(numpy 벡터화).

- 같은 날 사건과 관찰 중단이 함께 있으면 사건을 먼저 센다(관찰 중단 기록은 그날 위험 집합에 있다)
- 중앙값 = `S(t) ≤ 0.5`가 되는 가장 이른 `t`. 없으면 `None`
- `S(t)`의 95% 구간: Greenwood 분산 + 로그-로그 변환. `S(t) = 0`(그날 위험 집합이 모두 폐업)부터는 0
- 중앙값 구간: 아래 끝 = `S(t)` 구간 아래 끝이 0.5 이하가 되는 가장 이른 `t`,
  위 끝 = `S(t)` 구간 위 끝이 0.5 이하가 되는 가장 이른 `t`. 없으면 `None`
"""

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

_Z = 1.96
HALF = 0.5


@dataclass(frozen=True)
class KaplanMeier:
    n: int
    events: int
    times: npt.NDArray[np.int64]  # 사건이 있는 날(오름차순)
    survival: npt.NDArray[np.float64]
    lower: npt.NDArray[np.float64]
    upper: npt.NDArray[np.float64]
    median_days: int | None
    ci_days: tuple[int | None, int | None]


def _first_at_or_below(times: npt.NDArray[np.int64], curve: npt.NDArray[np.float64]) -> int | None:
    hit = np.flatnonzero(curve <= HALF)
    return None if hit.size == 0 else int(times[hit[0]])


def kaplan_meier(time_days: npt.ArrayLike, event: npt.ArrayLike) -> KaplanMeier:
    """`time_days`: 기록마다 폐업(사건) 또는 관찰 중단까지의 일수(0 이상), `event`: 폐업 여부."""
    time = np.asarray(time_days, dtype=np.int64)
    closed = np.asarray(event, dtype=bool)
    if time.shape != closed.shape:
        raise ValueError("time_days와 event의 길이가 달라요")
    if time.size and int(time.min()) < 0:
        raise ValueError("일수는 0 이상이어야 해요")
    at, deaths = np.unique(time[closed], return_counts=True)
    ordered = np.sort(time)
    # 그날 위험 집합 = 그날 이후(그날 포함)까지 관찰된 기록 — 같은 날 관찰 중단도 들어간다
    at_risk = (time.size - np.searchsorted(ordered, at, "left")).astype(np.float64)
    d = deaths.astype(np.float64)
    survival = np.cumprod(1.0 - d / at_risk)
    with np.errstate(divide="ignore", invalid="ignore"):
        greenwood = np.cumsum(np.where(at_risk > d, d / (at_risk * (at_risk - d)), np.inf))
        log_s = np.log(survival)
        se = np.sqrt(greenwood) / np.abs(log_s)
        widen = np.exp(_Z * se)
        lower = np.where(survival > 0, survival**widen, 0.0)
        upper = np.where(survival > 0, survival ** (1.0 / widen), 0.0)
    # S = 1에 머무는 경우는 사건이 없을 때뿐이라 위에서 생기지 않는다. 0으로 떨어진 뒤는 구간 0
    lower = np.nan_to_num(lower, nan=0.0)
    upper = np.nan_to_num(upper, nan=0.0)
    return KaplanMeier(
        n=int(time.size),
        events=int(closed.sum()),
        times=at.astype(np.int64),
        survival=survival,
        lower=lower,
        upper=upper,
        median_days=_first_at_or_below(at, survival),
        ci_days=(_first_at_or_below(at, lower), _first_at_or_below(at, upper)),
    )
