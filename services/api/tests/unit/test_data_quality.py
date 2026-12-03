"""자료 품질 기록 (T-114) — 개업연도별 개업 30일 안 폐업 비율. 기록은 모두 가상 예시다."""

from datetime import date

import pandas as pd

from app.location.stats.quality import (
    QualityRow,
    merge,
    read_csv,
    render,
    short_closure_rows,
    to_csv,
)

OCT, DEC = date(2026, 10, 7), date(2026, 12, 2)


def _frame() -> pd.DataFrame:
    rows = [
        # (pnu, floor, no_fixed_place, status, opened_on, closed_on)
        ("p1", "1", False, "closed", date(2023, 1, 1), date(2023, 1, 31)),  # 30일 → 짧은 기록
        ("p1", "1", False, "closed", date(2023, 2, 1), date(2023, 3, 4)),  # 31일
        ("p1", "1", False, "open", date(2023, 5, 1), None),
        ("p2", "B1", False, "closed", date(2004, 1, 1), date(2004, 1, 2)),  # 2004 이전
        ("p2", "B1", False, "closed", None, date(2010, 1, 1)),  # 개업일 없음
        ("p3", None, False, "closed", date(2023, 1, 1), date(2023, 1, 2)),  # 층 없음 → F 밖
        (None, "1", False, "closed", date(2023, 1, 1), date(2023, 1, 2)),  # 필지 없음 → F 밖
        ("p4", "1", True, "closed", date(2023, 1, 1), date(2023, 1, 2)),  # 고정 자리 없음
    ]
    return pd.DataFrame(
        rows, columns=["pnu", "floor", "no_fixed_place", "status", "opened_on", "closed_on"]
    )


def test_counts_follow_short_records_definition() -> None:
    rows = short_closure_rows(_frame(), OCT, "1/2/3")
    assert [(r.opened_year, r.records, r.short_30) for r in rows] == [
        ("2004 이전", 1, 1),
        ("2023", 3, 1),
        ("개업일 없음", 1, 0),
    ]


def test_merge_replaces_same_as_of_and_keeps_others() -> None:
    old = short_closure_rows(_frame(), OCT, "1/2/3")
    dec = [QualityRow(DEC, "4/5/6", "2023", 10, 2)]
    rows = merge(old, dec)
    assert len(rows) == 4
    again = merge(rows, short_closure_rows(_frame(), OCT, "1/2/3"))
    assert again == rows  # 같은 입력이면 같은 결과
    assert read_csv(to_csv(rows)) == rows


def test_render_puts_as_of_side_by_side() -> None:
    rows = merge(
        short_closure_rows(_frame(), OCT, "1/2/3"), [QualityRow(DEC, "4/5/6", "2023", 10, 2)]
    )
    text = render(rows)
    assert "| 개업연도 | 2026-10-07 (스냅샷 1/2/3) | 2026-12-02 (스냅샷 4/5/6) |" in text
    assert "| 2023 | 33.33% (1 / 3) | 20.00% (2 / 10) |" in text
    assert "| 2004 이전 | 100.00% (1 / 1) | - |" in text
    assert "결과를 본 뒤 고른 값" in text
