"""W1 빈 기간 감소 측정 스크립트 (analysis/w1_gap_fill.py, T-110 — docs/50 §7 "W1 사전 등록").

빈 기간 쓸기·창·자르기가 화면 연대기(apps/web/lib/chronicle.ts, timeline.ts `recordEnd`)와 같은지,
분모·대상·뺀 사유 셈이 사전 등록 정의와 같은지 본다. 원천 파일 없이 돈다. PNU·층·날짜는 모두
가상 예시다.
"""

import importlib.util
import statistics
import sys
from datetime import UTC, date, datetime, timedelta
from fractions import Fraction
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd
import pytest

from app.location.kinds import registry

ROOT = Path(__file__).resolve().parents[4]
SCRIPT = ROOT / "analysis" / "w1_gap_fill.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("w1_gap_fill", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclass가 모듈을 찾는다
    spec.loader.exec_module(module)
    return module


w1 = _load()

AS_OF = date(2026, 12, 2)
NOW = AS_OF.toordinal()


def day(value: str) -> int:
    return date.fromisoformat(value).toordinal()


def bar(start: str, end: str) -> tuple[int, int]:
    return day(start), day(end)


# ---- 막대 (timeline.ts recordEnd, chronicle.ts) ----------


def test_record_end_mirrors_timeline() -> None:
    closed = date(2020, 1, 1)
    assert w1.record_end(closed, "closed", AS_OF) == closed
    assert w1.record_end(closed, "open", AS_OF) == closed  # closed_on이 먼저
    assert w1.record_end(None, "open", AS_OF) == AS_OF
    assert w1.record_end(None, "suspended", AS_OF) == AS_OF
    assert w1.record_end(None, "closed", AS_OF) is None  # 폐업인데 날짜 없음
    assert w1.record_end(None, "other", AS_OF) is None  # 등록취소·전출인데 날짜 없음
    assert w1.record_end(closed, "other", AS_OF) == closed
    assert w1.record_end(None, None, AS_OF) is None


def test_to_bar_mirrors_chronicle() -> None:
    assert w1.to_bar(None, date(2020, 1, 1), "closed", AS_OF) is None  # 개업일 미상
    assert w1.to_bar(date(2020, 1, 1), None, "closed", AS_OF) is None  # 끝 날짜 미상
    assert w1.to_bar(date(2020, 1, 1), None, "open", AS_OF) == (day("2020-01-01"), NOW)
    # 폐업일이 개업일보다 이르면 길이 0
    assert w1.to_bar(date(2020, 1, 1), date(2019, 1, 1), "closed", AS_OF) == (
        day("2020-01-01"),
        day("2020-01-01"),
    )
    # 폐업일 > 기준일 → 기준일, 개업일 > 기준일 → 기준일의 길이 0
    assert w1.to_bar(date(2026, 1, 1), date(2027, 1, 1), "closed", AS_OF) == (
        day("2026-01-01"),
        NOW,
    )
    assert w1.to_bar(date(2027, 1, 1), None, "open", AS_OF) == (NOW, NOW)


# ---- 빈 기간 쓸기 (chronicle.ts) ----------


def test_adjacent_bars_leave_no_gap() -> None:
    bars = [bar("2010-01-01", "2015-01-01"), bar("2015-01-01", "2026-12-02")]
    assert w1.gap_days(bars, day("2010-01-01"), NOW) == 0


def test_overlapping_bar_fills_gap() -> None:
    bars = [
        bar("2010-01-01", "2012-01-01"),
        bar("2014-01-01", "2026-12-02"),
        bar("2011-06-01", "2014-03-01"),
    ]
    assert w1.gap_days(bars, day("2010-01-01"), NOW) == 0


def test_30_days_is_not_a_gap_31_is() -> None:
    start = day("2020-01-01")
    assert w1.gap_days([(start, start + 10), (start + 40, NOW)], start, NOW) == 0
    assert w1.gap_days([(start, start + 10), (start + 41, NOW)], start, NOW) == 31


def test_final_gap_until_as_of_uses_same_threshold() -> None:
    assert w1.gap_days([(NOW - 100, NOW - 30)], NOW - 100, NOW) == 0
    assert w1.gap_days([(NOW - 100, NOW - 31)], NOW - 100, NOW) == 31


def test_long_gaps_add_up_and_order_does_not_matter() -> None:
    bars = [
        bar("2010-01-01", "2012-01-01"),
        bar("2015-01-01", "2016-01-01"),
        bar("2016-01-20", "2018-01-01"),  # 19일 틈 — 빈 기간 아님
    ]
    expected = (day("2015-01-01") - day("2012-01-01")) + (NOW - day("2018-01-01"))
    assert w1.gap_days(bars, day("2010-01-01"), NOW) == expected
    assert w1.gap_days(list(reversed(bars)), day("2010-01-01"), NOW) == expected


def test_bar_outside_window_is_rejected() -> None:
    with pytest.raises(ValueError):
        w1.gap_days([bar("2009-01-01", "2012-01-01")], day("2010-01-01"), NOW)


def test_clip_to_window() -> None:
    start = day("2010-01-01")
    assert w1.clip(bar("2005-01-01", "2012-01-01"), start) == (start, day("2012-01-01"))
    assert w1.clip(bar("2005-01-01", "2009-12-31"), start) is None
    assert w1.clip(bar("2005-01-01", "2010-01-01"), start) == (start, start)
    assert w1.clip(bar("2011-01-01", "2012-01-01"), start) == bar("2011-01-01", "2012-01-01")


# ---- 층키 하나 (창·자르기) ----------


def test_new_bar_before_window_does_not_widen_window() -> None:
    as_of = date(2017, 1, 1)
    food = [bar("2015-01-01", "2016-01-01")]
    # 창(2015-01-01~)보다 먼저 끝나는 새 막대. 창이 넓어지면 2012~2015 빈 기간이 생긴다
    gaps = w1.floor_gaps(food, {"beauty": [bar("2010-01-01", "2012-01-01")]}, as_of)
    assert gaps.g0 == 366
    assert gaps.g1 == 366
    # 창 시작 전에 시작해 창 안으로 들어오는 막대는 창 안의 부분만 덮는다
    gaps = w1.floor_gaps(food, {"beauty": [bar("2010-01-01", "2016-06-01")]}, as_of)
    assert gaps.g1 == day("2017-01-01") - day("2016-06-01")


def test_open_record_covers_until_as_of() -> None:
    food = [
        w1.to_bar(date(2010, 1, 1), date(2012, 1, 1), "closed", AS_OF),
        w1.to_bar(date(2015, 1, 1), None, "open", AS_OF),
    ]
    gaps = w1.floor_gaps(food, {}, AS_OF)
    assert gaps.g0 == 1096  # 2012-01-01 ~ 2015-01-01, 끝(기준일까지)은 영업 중 막대가 덮는다


def test_floor_without_drawable_food_has_no_window() -> None:
    assert w1.floor_gaps([], {"beauty": [bar("2010-01-01", "2012-01-01")]}, AS_OF) is None


# 손으로 센 층 하나 (기준일 2026-12-02)
# 식품: A 2010-03-01~2012-02-29 폐업, B 2014-07-01~2016-01-15 폐업, C 2019-05-01~ 영업 중
# G0 = (2012-02-29 → 2014-07-01) 853 + (2016-01-15 → 2019-05-01) 1202 = 2055
# 미용업 2012-03-10~2013-12-31 → 첫 빈 기간이 10일(31일 미만)·182일로 나뉜다
# 약국 2016-01-20~2019-04-15 → 둘째 빈 기간이 5일·16일(둘 다 31일 미만)로 나뉜다
# 노래연습장업 2005-01-01~2010-06-01 → 창 시작으로 잘려 A 안에 든다. 이용업 1995~2000 → 창 밖
# G1 = 182, r = 1873/2055
HAND_FOOD = [
    ("general_restaurant", "2010-03-01", "2012-02-29", "closed"),
    ("rest_restaurant", "2014-07-01", "2016-01-15", "closed"),
    ("general_restaurant", "2019-05-01", None, "open"),
]
HAND_NEW = {
    "beauty": [("2012-03-10", "2013-12-31", "closed")],
    "pharmacy": [("2016-01-20", "2019-04-15", "closed")],
    "karaoke": [("2005-01-01", "2010-06-01", "closed")],
    "barber": [("1995-01-01", "2000-01-01", "closed")],
}


def _bars(rows: list[tuple[str, str | None, str]]) -> list[tuple[int, int]]:
    out = []
    for opened, closed, status in rows:
        made = w1.to_bar(
            date.fromisoformat(opened),
            None if closed is None else date.fromisoformat(closed),
            status,
            AS_OF,
        )
        assert made is not None
        out.append(made)
    return out


def test_hand_computed_floor() -> None:
    food = _bars([(opened, closed, status) for _, opened, closed, status in HAND_FOOD])
    new = {code: _bars(rows) for code, rows in HAND_NEW.items()}
    gaps = w1.floor_gaps(food, new, AS_OF)
    assert gaps.g0 == 2055
    assert gaps.g1 == 182
    assert dict(gaps.by_kind) == {
        "beauty": 182 + 1202,
        "pharmacy": 853,
        "karaoke": 2055,
        "barber": 2055,
    }
    assert w1.reduction(gaps.g0, gaps.g1) == Fraction(1873, 2055)


# ---- 중앙값·사분위·판정 ----------


def test_quantiles_match_inclusive_method() -> None:
    values = [Fraction(1), Fraction(0), Fraction(1, 2), Fraction(1, 4)]
    assert w1.median(values) == Fraction(3, 8)  # 짝수 개: 가운데 두 값의 평균
    assert w1.quantile(values, Fraction(1, 4)) == Fraction(3, 16)
    assert w1.quantile(values, Fraction(3, 4)) == Fraction(5, 8)
    expected = statistics.quantiles(values, n=4, method="inclusive")
    assert [w1.quantile(values, Fraction(q, 4)) for q in (1, 2, 3)] == expected
    assert w1.median([Fraction(1, 3)]) == Fraction(1, 3)
    with pytest.raises(ValueError):
        w1.median([])


def test_reduction_needs_a_gap() -> None:
    assert w1.reduction(100, 75) == Fraction(1, 4)
    with pytest.raises(ValueError):
        w1.reduction(0, 0)


def _measurement(pairs: list[tuple[int, int]]) -> Any:
    result = w1.Measurement(
        as_of=AS_OF, food=None, kinds={}, denominator=len(pairs), keys_with_new=0,
        keys_with_new_drawable=0,
    )  # fmt: skip
    result.targets = [w1.FloorGaps(g0=g0, g1=g1, by_kind={}) for g0, g1 in pairs]
    return result


def test_pass_is_median_at_least_25_percent() -> None:
    # r = 0, 1/4, 1/2 → 중앙값 1/4 → 통과 (경계 포함)
    assert _measurement([(100, 100), (100, 75), (100, 50)]).passed()
    # r = 0, 0.24, 1 → 중앙값 0.24 → 미달
    assert not _measurement([(100, 100), (100, 76), (100, 0)]).passed()
    assert _measurement([(100, 0), (100, 100)]).g1_zero() == 1


# ---- 기록 → 분모·대상·사유 셈 (measure) ----------

K1 = ("1121510700100470001", "1")  # 가상 예시 PNU
K2 = ("1121510700100470001", "2")
K3 = ("1121510700100470001", "B1")
K4 = ("1121510700100480000", "1")
COLUMNS = ["license_type", "pnu", "floor", "status", "opened_on", "closed_on", "no_fixed_place"]


def rec(
    kind: str,
    key: tuple[str | None, str | None],
    status: str,
    opened: str | None,
    closed: str | None = None,
    *,
    no_fixed: bool = False,
) -> dict[str, object]:
    return {
        "license_type": kind,
        "pnu": key[0],
        "floor": key[1],
        "status": status,
        "opened_on": None if opened is None else date.fromisoformat(opened),
        "closed_on": None if closed is None else date.fromisoformat(closed),
        "no_fixed_place": no_fixed,
    }


def frame(rows: list[dict[str, object]]) -> pd.DataFrame:
    records = pd.DataFrame(rows, columns=COLUMNS)
    return records.astype(object).where(records.notna(), None)  # normalize()와 같은 빈 값


def food_records() -> pd.DataFrame:
    rows = [rec(kind, K1, status, opened, closed) for kind, opened, closed, status in HAND_FOOD]
    rows += [
        rec("bakery", K1, "closed", None, "2018-01-01"),  # 개업일 미상: 기록 수에는 든다
        rec("general_restaurant", K1, "closed", "2013-01-01", "2014-01-01", no_fixed=True),
        rec("general_restaurant", K2, "closed", "2011-01-01", "2012-01-01"),  # 보이는 기록 1건
        rec("general_restaurant", K2, "open", "2013-01-01", no_fixed=True),
        rec("general_restaurant", K3, "closed", None, "2012-01-01"),  # 그릴 수 있는 기록 없음
        rec("rest_restaurant", K3, "closed", "2012-01-01"),  # 폐업인데 날짜 없음
        rec("general_restaurant", K4, "closed", "2018-01-01", "2020-01-01"),
        rec("bakery", K4, "suspended", "2020-01-01"),  # 기준일까지 덮는다 → G0 = 0
        rec("general_restaurant", (K4[0], None), "closed", "2001-01-01", "2002-01-01"),  # 층 없음
    ]
    return frame(rows)


def kind_records() -> dict[str, pd.DataFrame]:
    beauty = [
        rec("beauty", K1, *("closed", "2012-03-10", "2013-12-31")),
        rec("beauty", K1, "closed", "2015-01-01"),  # 그릴 수 없음(폐업인데 날짜 없음)
        rec("beauty", K1, "open", "2027-01-01"),  # 개업일 > 기준일
        rec("beauty", (None, "1"), "open", "2016-01-20"),  # PNU 실패
        rec("beauty", (K1[0], None), "open", "2016-01-20"),  # 층 미상
        rec("beauty", K4, "other", "2019-01-01"),  # 그릴 수 없음(전출인데 날짜 없음)
        rec("beauty", (None, None), "open", "2016-01-20", no_fixed=True),
    ]
    out = {"beauty": frame(beauty)}
    for code, rows in HAND_NEW.items():
        if code != "beauty":
            out[code] = frame([rec(code, K1, status, o, c) for o, c, status in rows])
    out["optician"] = frame([])
    out["pc_room"] = frame([rec("pc_room", K1, "open", "2026-12-03")])  # 개업일 > 기준일
    return out


def test_measure_denominator_targets_and_reasons() -> None:
    result = w1.measure(food_records(), kind_records(), AS_OF)
    food = result.food
    assert food.records == 12
    assert food.no_fixed_place == 2
    assert food.keyed_visible == 4 + 1 + 2 + 2  # K1 4건(날짜 미상 포함), K2 1, K3 2, K4 2
    assert food.floor_keys == 4
    assert food.denominator_all == 3  # K1, K3, K4 (K2는 보이는 기록 1건)
    assert food.excluded_no_drawable == 1  # K3
    assert food.undrawable_on_denominator == 1 + 2  # K1 개업일 미상, K3 두 건
    assert result.denominator == 2
    assert [(item.g0, item.g1) for item in result.targets] == [(2055, 182)]  # K4는 G0 = 0
    assert result.targets[0].by_kind["pc_room"] == 2055
    assert result.targets[0].by_kind["optician"] == 2055
    assert result.keys_with_new == 2  # K1, K4 (K4는 그릴 수 없는 새 기록만)
    assert result.keys_with_new_drawable == 1
    assert result.kinds["beauty"] == w1.KindCounts(
        records=7,
        no_fixed_place=1,
        pnu_missing=1,
        floor_missing=1,
        opened_after_as_of=1,
        undrawable=2,
        drawable=1,
        visible_on_denominator=3,
        drawable_on_denominator=1,
    )
    assert result.kinds["pc_room"].opened_after_as_of == 1
    assert result.kinds["barber"].drawable_on_denominator == 1  # 붙었지만 창 밖이라 덮지 않는다
    assert result.median_r() == Fraction(1873, 2055)
    assert result.passed()


def test_render_reports_values_without_record_details() -> None:
    result = w1.measure(food_records(), kind_records(), AS_OF)
    current = registry()
    when = datetime(2026, 12, 2, 22, 0, tzinfo=w1.SEOUL)

    def source(code: str) -> Any:
        return w1.SourceFile(
            label=f"data/raw/x/{code}.csv", kind=current.get(code), rows=1, sha256="0" * 64,
            updated_max=when,
        )  # fmt: skip

    report = w1.render(
        result,
        food_files={code: source(code) for code in current.members("food3")},
        kind_files={code: source(code) for code in w1.CANDIDATES},
        legal_dong="data/raw/x/legal.csv",
        measured_on=date(2026, 12, 7),
        command="python analysis/w1_gap_fill.py",
    )
    assert "**통과**" in report
    assert "91.14%" in report  # 1873/2055
    assert w1.DEFINITION_COMMIT in report
    assert K1[0] not in report  # 층키(PNU)는 내지 않는다


def test_as_of_is_earliest_file_maximum_as_seoul_date() -> None:
    seoul = w1.SEOUL
    files = [
        datetime(2026, 12, 3, 9, 0, tzinfo=seoul),
        datetime(2026, 12, 2, 22, 47, tzinfo=seoul),
        datetime(2026, 12, 4, 1, 0, tzinfo=seoul),
    ]
    assert w1.as_of_from(files) == date(2026, 12, 2)
    # UTC로 2일 16:30은 서울 3일 01:30
    utc = datetime(2026, 12, 2, 16, 30, tzinfo=UTC)
    assert w1.as_of_from([utc, utc + timedelta(days=1)]) == date(2026, 12, 3)


def test_source_updated_max_skips_unparsed_values() -> None:
    data = pd.DataFrame({"데이터갱신시점": ["2026-12-01 10:00:00", "", "2026-12-02 22:47:53", "x"]})
    assert w1.source_updated_max(data) == datetime(2026, 12, 2, 22, 47, 53, tzinfo=w1.SEOUL)
    with pytest.raises(ValueError):
        w1.source_updated_max(pd.DataFrame({"데이터갱신시점": ["", "x"]}))
