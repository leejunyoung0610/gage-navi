"""자료 품질 기록 — 개업연도별 "개업 30일 안 폐업" 비율 (T-114, docs/runbooks/monthly-refresh.md).

정의는 `analysis/short_records.py` 1절과 같다(T-126): 층키 기록 집합 `F`(`pnu`·층 있음, 고정된 자리,
숨김 포함) 중 `status = 'closed'`이고 `closed_on − opened_on ≤ 30일`인 기록의 비율, 개업연도별
(2005년 이전은 한 줄, 개업일 없음은 한 줄). 30일은 T-126에서 결과를 본 뒤 고른 값이다.
**이 값으로 기준율 정의·판정을 바꾸지 않는다**(2026-12-02 사용자 결정, docs/80 T-114).

기록은 기준일마다 쌓는다: CSV(기계용 원본, 기준일·개업연도마다 한 줄)에 이번 기준일 줄을 바꿔 넣고,
마크다운 표(개업연도 × 기준일)를 다시 그린다. 손으로 옮겨 적는 단계가 없다. 순수 계산만 한다.
"""

import csv
import io
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import pandas as pd

from app.location.history.build import SINCE, statistical

SHORT_DAYS = 30  # T-126에서 결과를 본 뒤 고른 값
BEFORE_SINCE = f"{SINCE.year - 1} 이전"
NO_OPENED = "개업일 없음"
CSV_FIELDS = ("as_of", "snapshot_ids", "opened_year", "records", "short_30")


@dataclass(frozen=True)
class QualityRow:
    as_of: date
    snapshot_ids: str  # 종류별 현재 스냅샷 번호, 예: "1/2/3" (재현용)
    opened_year: str
    records: int
    short_30: int


def _order(label: str) -> tuple[int, str]:
    if label == BEFORE_SINCE:
        return (0, label)
    if label == NO_OPENED:
        return (2, label)
    return (1, label)


def short_closure_rows(records: pd.DataFrame, as_of: date, snapshot_ids: str) -> list[QualityRow]:
    """`records`는 `license_record`의 기준율 그룹 기록 전체(docs/10 §7.0 — 잡이 고른다).

    열: `pnu, floor, no_fixed_place, status, opened_on, closed_on`.
    """
    floor_records = statistical(records[records["pnu"].notna()])
    opened = pd.to_datetime(floor_records["opened_on"], errors="coerce")
    closed = pd.to_datetime(floor_records["closed_on"], errors="coerce")
    tenure = (closed - opened).dt.days
    short = ((floor_records["status"] == "closed") & (tenure <= SHORT_DAYS)).fillna(False)
    year = opened.dt.year
    label = year.where(year >= SINCE.year).astype("Int64").astype(str)
    label = label.where(year >= SINCE.year, BEFORE_SINCE).where(opened.notna(), NO_OPENED)
    grouped = short.astype(int).groupby(label)
    sizes, sums = grouped.size(), grouped.sum()
    return [
        QualityRow(as_of, snapshot_ids, str(key), int(sizes[key]), int(sums[key]))
        for key in sorted(sizes.index, key=lambda k: _order(str(k)))
    ]


def read_csv(text: str) -> list[QualityRow]:
    if not text.strip():
        return []
    return [
        QualityRow(
            date.fromisoformat(row["as_of"]),
            row["snapshot_ids"],
            row["opened_year"],
            int(row["records"]),
            int(row["short_30"]),
        )
        for row in csv.DictReader(io.StringIO(text))
    ]


def merge(existing: list[QualityRow], new: list[QualityRow]) -> list[QualityRow]:
    """이번 기준일 줄을 바꿔 넣는다(같은 입력이면 같은 결과). 기준일 하나에 한 열이다 —
    같은 파일을 다시 적용(`--reapply`)해 스냅샷 번호가 바뀌어도 열이 늘지 않는다.
    다른 기준일 줄은 그대로 둔다.
    """
    keys = {row.as_of for row in new}
    kept = [row for row in existing if row.as_of not in keys]
    return sorted(kept + new, key=lambda r: (r.as_of, r.snapshot_ids, _order(r.opened_year)))


def to_csv(rows: list[QualityRow]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_FIELDS)
    for row in rows:
        writer.writerow(
            [row.as_of.isoformat(), row.snapshot_ids, row.opened_year, row.records, row.short_30]
        )
    return buffer.getvalue()


def _pct(part: int, whole: int) -> str:
    if whole == 0:
        return "-"
    value = (Decimal(part) * 100 / Decimal(whole)).quantize(Decimal("0.01"), ROUND_HALF_UP)
    return f"{value}%"


def render(rows: list[QualityRow]) -> str:
    """개업연도 × 기준일 표. 칸 = "비율 (30일 안 폐업 / `F` 기록 수)".

    기준일은 오래된 순으로 왼쪽부터.
    """
    columns = sorted({(row.as_of, row.snapshot_ids) for row in rows})
    years = sorted({row.opened_year for row in rows}, key=_order)
    cell = {(row.as_of, row.snapshot_ids, row.opened_year): row for row in rows}
    head = [f"{as_of.isoformat()} (스냅샷 {ids})" for as_of, ids in columns]
    lines = [
        "# 자료 품질 기록 — 개업연도별 개업 30일 안 폐업 비율",
        "",
        "`jobs.record_data_quality`가 갱신 때마다 만든다(손으로 고치지 않는다). "
        "원본 값은 같은 폴더의 "
        "`short_closures.csv`.",
        "",
        "- 정의: 층키 기록 집합 `F`(`pnu`·층 있음, 고정된 자리, 숨김 포함) 중 "
        "`status = 'closed'`이고 `closed_on − opened_on ≤ 30일`인 기록의 비율"
        "(`analysis/short_records.py` 1절, T-126과 같다)",
        "- **30일은 T-126에서 결과를 본 뒤 고른 값이에요.** 늘어난 원인은 확인하지 않았어요. "
        "이 값으로 기준율 정의·판정을 바꾸지 않아요(docs/80 T-114)",
        "- 칸 = 비율 (30일 안 폐업 / `F` 기록 수). 열 = 갱신한 데이터의 기준일(오래된 순)",
        "",
        "| 개업연도 | " + " | ".join(head) + " |",
        "|---|" + "---|" * len(columns),
    ]
    for year in years:
        cells = []
        for as_of, ids in columns:
            row = cell.get((as_of, ids, year))
            cells.append(
                "-"
                if row is None
                else f"{_pct(row.short_30, row.records)} ({row.short_30:,} / {row.records:,})"
            )
        lines.append(f"| {year} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"
