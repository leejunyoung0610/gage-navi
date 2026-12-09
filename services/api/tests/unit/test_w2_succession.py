"""W2 업종 이어받기 기준율 스크립트 (analysis/w2_succession.py, T-145 — docs/50 §7 "W2 사전 등록").

직전 가게 고르기(가장 늦은 폐업·같은 날 제외·급증일 제외·자기 제외·동률)와 같은 업태 판정,
판정 업태·차이 있음·통과 규칙이 사전 등록 정의와 같은지 본다. 원천 파일 없이 돈다.
PNU·층·날짜·업태는 모두 가상 예시다.
"""

import importlib.util
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
SCRIPT = ROOT / "analysis" / "w2_succession.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("w2_succession", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


w2 = _load()

AS_OF = date(2026, 12, 2)
PNU = "1199999999100010001"  # 가상 예시


def _record(**values: Any) -> dict[str, Any]:
    base = {
        "license_type": "general_restaurant",
        "pnu": PNU,
        "floor": "1",
        "status": "closed",
        "opened_on": None,
        "closed_on": None,
        "bulk_closure": False,
        "stale_suspect": False,
        "stale_area_match": False,
        "no_fixed_place": False,
        "biz_category": "분식",
        "area_m2": None,
        "sigungu_code": PNU[:5],
        "suppressed": False,
    }
    base.update(values)
    return base


def _frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    frame = pd.DataFrame(rows)
    frame["id"] = frame.index
    return frame


def _preds(frame: pd.DataFrame) -> dict[int, Any]:
    return w2.find_predecessors(frame, frame["bulk_closure"], list(frame.index))


def test_직전_가게는_개업일보다_먼저_폐업한_기록_중_가장_늦은_것() -> None:
    frame = _frame(
        [
            _record(opened_on=date(2010, 1, 1), closed_on=date(2012, 1, 1), biz_category="한식"),
            _record(opened_on=date(2012, 2, 1), closed_on=date(2014, 1, 1), biz_category="분식"),
            _record(opened_on=date(2015, 1, 1), closed_on=None, status="open", biz_category="분식"),
        ]
    )
    preds = _preds(frame)
    assert preds[0].kind == "none"
    assert (preds[1].kind, preds[1].category) == ("ok", "한식")
    assert (preds[2].kind, preds[2].category, preds[2].closed_on) == (
        "ok",
        "분식",
        date(2014, 1, 1),
    )


def test_같은_날_폐업은_세지_않고_급증일_폐업도_세지_않는다() -> None:
    frame = _frame(
        [
            _record(opened_on=date(2010, 1, 1), closed_on=date(2011, 1, 1), biz_category="한식"),
            # 급증일 폐업 — 세지 않는다
            _record(
                opened_on=date(2011, 2, 1),
                closed_on=date(2013, 1, 1),
                biz_category="커피숍",
                bulk_closure=True,
            ),
            # 이 가게 개업일과 같은 날 폐업 — 세지 않는다
            _record(opened_on=date(2013, 2, 1), closed_on=date(2014, 3, 1), biz_category="호프"),
            _record(opened_on=date(2014, 3, 1), closed_on=None, status="open", biz_category="분식"),
        ]
    )
    pred = _preds(frame)[3]
    assert (pred.kind, pred.category) == ("ok", "한식")


def test_다른_층키와_자기_자신은_직전_가게가_아니다() -> None:
    frame = _frame(
        [
            _record(floor="2", opened_on=date(2010, 1, 1), closed_on=date(2011, 1, 1)),
            # 원자료 오류: 폐업일이 개업일보다 이르다 — 자기 자신을 직전으로 세지 않는다
            _record(opened_on=date(2012, 1, 1), closed_on=date(2011, 6, 1)),
        ]
    )
    assert _preds(frame)[1].kind == "none"


def test_같은_날_폐업한_기록이_둘이고_업태가_다르면_모호_같으면_그_업태() -> None:
    rows = [
        _record(opened_on=date(2010, 1, 1), closed_on=date(2012, 1, 1), biz_category="한식"),
        _record(opened_on=date(2010, 5, 1), closed_on=date(2012, 1, 1), biz_category="분식"),
        _record(opened_on=date(2013, 1, 1), closed_on=None, status="open"),
    ]
    assert _preds(_frame(rows))[2].kind == "ambiguous"
    rows[1]["biz_category"] = "한식"
    pred = _preds(_frame(rows))[2]
    assert (pred.kind, pred.category) == ("ok", "한식")


def test_빈_업태도_한_가지로_세어_섞이면_모호() -> None:
    rows = [
        _record(opened_on=date(2010, 1, 1), closed_on=date(2012, 1, 1), biz_category=None),
        _record(opened_on=date(2010, 5, 1), closed_on=date(2012, 1, 1), biz_category="한식"),
        _record(opened_on=date(2013, 1, 1), closed_on=None, status="open"),
    ]
    assert _preds(_frame(rows))[2].kind == "ambiguous"


def test_기타_계열() -> None:
    assert w2.is_other("기타")
    assert w2.is_other("기타 휴게음식점")
    assert not w2.is_other("기타휴게")  # 공백 없는 원문은 기타 계열이 아니다
    assert not w2.is_other("분식")


def _cell(events: int, n: int) -> Any:
    return w2.cell(events, n)


def test_판정_업태는_두_칸_모두_100건_이상이고_기타_계열이_아니다() -> None:
    row = w2.judge_category("분식", _cell(80, 200), _cell(20, 200))
    assert row.eligible and row.differs and row.direction == "같음이 높음"
    assert not w2.judge_category("분식", _cell(80, 200), _cell(20, 99)).eligible
    assert not w2.judge_category("기타", _cell(80, 200), _cell(20, 200)).eligible
    reverse = w2.judge_category("한식", _cell(20, 200), _cell(80, 200))
    assert reverse.differs and reverse.direction == "같음이 낮음"


def test_구간이_겹치면_차이_없음() -> None:
    row = w2.judge_category("분식", _cell(100, 200), _cell(105, 200))
    assert row.eligible and not row.differs and row.direction is None


def _pairs(categories: dict[str, tuple[int, int, int, int]]) -> pd.DataFrame:
    """업태 → (같음 사건, 같음 n, 바꿈 사건, 바꿈 n) — 가상 예시."""
    rows = []
    for category, (se, sn, we, wn) in categories.items():
        rows += [{"pred_category": category, "same": True, "event": i < se} for i in range(sn)]
        rows += [{"pred_category": category, "same": False, "event": i < we} for i in range(wn)]
    return pd.DataFrame(rows)


def test_차이_있음_업태가_5개_이상이면_통과() -> None:
    differing = {f"업태{i}": (80, 200, 20, 200) for i in range(5)}
    assert w2.judge(_pairs(differing)).passed
    four = {f"업태{i}": (80, 200, 20, 200) for i in range(4)}
    four["기타"] = (80, 200, 20, 200)  # 기타 계열은 세지 않는다
    judgement = w2.judge(_pairs(four))
    assert len(judgement.differing) == 4 and not judgement.passed
    assert judgement.pooled_same is not None and judgement.pooled_same.n == 1000


def test_측정_끝까지_코호트_짝_빠진_수() -> None:
    rows = [
        # 층키 A: 한식 → 분식(같음 아님) → 분식(같음)
        _record(opened_on=date(2006, 1, 1), closed_on=date(2008, 1, 1), biz_category="한식"),
        _record(opened_on=date(2008, 3, 1), closed_on=date(2010, 1, 1), biz_category="분식"),
        _record(opened_on=date(2010, 3, 1), closed_on=date(2016, 1, 1), biz_category="분식"),
        # 층키 B: 직전 없음
        _record(floor="2", opened_on=date(2009, 1, 1), closed_on=date(2010, 1, 1)),
        # 층키 C: 이번 업태 비어 있음
        _record(floor="3", opened_on=date(2006, 1, 1), closed_on=date(2007, 1, 1)),
        _record(
            floor="3", opened_on=date(2007, 6, 1), closed_on=None, status="open", biz_category=None
        ),
        # 코호트 밖(2005년 이전 개업)이지만 직전 가게로는 쓴다
        _record(
            floor="4", opened_on=date(2001, 1, 1), closed_on=date(2006, 1, 1), biz_category="호프"
        ),
        _record(
            floor="4",
            opened_on=date(2006, 3, 1),
            closed_on=None,
            status="open",
            biz_category="호프",
        ),
    ]
    result = w2.measure(_frame(rows), AS_OF)
    assert result.cohort == 7  # 2001년 개업 기록만 빠진다
    assert result.no_predecessor == 3  # A의 첫 기록, B, C의 첫 기록
    assert result.blank_category == 1
    assert result.pairs == 3
    pooled_same, pooled_switch = result.main.pooled_same, result.main.pooled_switch
    assert pooled_same is not None and pooled_same.n == 2  # 분식→분식, 호프→호프
    assert pooled_switch is not None and pooled_switch.n == 1  # 한식→분식
    # 분식→분식은 6년 가까이 영업해 사건 아님, 호프는 영업 중, 한식→분식은 2년 안에 폐업
    assert pooled_same.events == 0 and pooled_switch.events == 1
    assert result.sensitivity_pairs == 3  # 셋 다 직전 폐업 뒤 365일 안에 개업


def test_리포트_비율은_소수_첫째_자리() -> None:
    assert w2.pct(Decimal("0.12345")) == "12.3%"
    assert w2.pct(Decimal("0.12350")) == "12.4%"
