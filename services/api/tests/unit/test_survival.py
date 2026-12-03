"""Kaplan–Meier 중앙값과 Brookmeyer–Crowley 구간 (docs/10 §7.6) — 손으로 계산한 가상 예시."""

import math

import numpy as np
import pytest

from app.location.stats.survival import kaplan_meier

# 가상 예시: (일, 폐업 여부) — (1,폐업) (2,폐업) (2,관찰 중단) (3,폐업) (4,관찰 중단) (5,폐업)
# 손 계산:
#   t=1: 위험 6, 폐업 1 → S = 5/6            V = 1/30
#   t=2: 위험 5(같은 날 관찰 중단 포함), 폐업 1 → S = 2/3   V = 1/30 + 1/20 = 1/12
#   t=3: 위험 3, 폐업 1 → S = 4/9 (≤ 0.5 → 중앙값 3)    V = 1/12 + 1/6 = 1/4
#   t=5: 위험 1, 폐업 1 → S = 0
# 로그-로그 구간 S^exp(±1.96·sqrt(V)/|ln S|):
#   t=1: 아래 0.2732 (≤ 0.5 → 중앙값 구간 아래 끝 1), 위 0.9747
#   t=2: 위 0.9044, t=3: 위 0.7849, t=5: S = 0 → 구간 0 (위 끝 ≤ 0.5 → 중앙값 구간 위 끝 5)
TIMES = np.array([1, 2, 2, 3, 4, 5])
EVENTS = np.array([True, True, False, True, False, True])


def test_hand_computed_example() -> None:
    result = kaplan_meier(TIMES, EVENTS)
    assert result.n == 6
    assert result.events == 4
    assert result.median_days == 3
    assert result.ci_days == (1, 5)


def test_survival_curve_and_bounds_match_hand_values() -> None:
    result = kaplan_meier(TIMES, EVENTS)
    assert list(result.times) == [1, 2, 3, 5]
    assert result.survival == pytest.approx([5 / 6, 2 / 3, 4 / 9, 0.0])
    s1 = 5 / 6
    se1 = math.sqrt(1 / 30) / abs(math.log(s1))
    assert result.lower[0] == pytest.approx(s1 ** math.exp(1.96 * se1))
    assert result.upper[0] == pytest.approx(s1 ** math.exp(-1.96 * se1))
    assert result.lower[0] == pytest.approx(0.2732, abs=1e-4)
    assert result.upper[2] == pytest.approx(0.7849, abs=1e-4)
    assert result.lower[3] == 0.0 and result.upper[3] == 0.0


def test_event_counted_before_censoring_on_same_day() -> None:
    # 같은 날 폐업 1·관찰 중단 1: 관찰 중단 기록도 그날 위험 집합에 있다 → S = 1 − 1/2
    result = kaplan_meier(np.array([1, 1]), np.array([True, False]))
    assert result.survival == pytest.approx([0.5])
    assert result.median_days == 1


def test_not_reached_when_survival_stays_above_half() -> None:
    # 가상 예시: 4곳 중 1곳만 폐업 → S = 3/4, 중앙값 없음
    result = kaplan_meier(np.array([2, 5, 7, 9]), np.array([True, False, False, False]))
    assert result.median_days is None
    assert result.ci_days[1] is None


def test_zero_day_closure_is_an_event() -> None:
    result = kaplan_meier(np.array([0, 0, 3, 4]), np.array([True, True, False, False]))
    assert result.median_days == 0


def test_no_events() -> None:
    result = kaplan_meier(np.array([3, 4]), np.array([False, False]))
    assert result.events == 0
    assert result.median_days is None
    assert result.ci_days == (None, None)


def test_empty() -> None:
    result = kaplan_meier(np.array([], dtype=int), np.array([], dtype=bool))
    assert result.n == 0
    assert result.median_days is None


def test_rejects_negative_time() -> None:
    with pytest.raises(ValueError):
        kaplan_meier(np.array([-1, 2]), np.array([True, True]))
