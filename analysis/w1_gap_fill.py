"""W1 빈 기간 감소 측정 (T-110) — docs/50 §7 "W1 사전 등록"의 정의 그대로.

질문: 식품 3종 층 연대기(화면 `apps/web/lib/chronicle.ts`)에 후보 6종(미용업·이용업·약국·
안경업·노래연습장업·인터넷컴퓨터게임시설제공업) 막대를 더하면 빈 기간이 얼마나 줄어드는가.
판정: 빈 기간이 있는 층키의 감소율 중앙값이 25% 이상이면 통과(ADR-033 P1 계속).

정의·분모·판정·조치는 측정 전에 커밋했다(커밋 "T-110: W1 빈 기간 감소 사전 등록(측정 전)").
결과를 본 뒤에는 바꾸지 않는다. 문장만으로 갈리던 곳은 아래 "정의 해석"으로 측정 전에 정했다.
리포트의 "정의"·"정의 해석" 절은 이 docstring의 두 절을 그대로 옮긴다.

파일 → 숫자. DB를 쓰지 않는다(ADR-033 통계 범위 가드 — 새 종류는 T-111 전에 적재하지
않는다). 같은 입력이면 같은 결과다(난수 없음). 업소 이름·주소·관리번호는 내지 않는다.

실행 (저장소 루트에서):
    cd services/api && PYTHONPATH=. uv run python ../../analysis/w1_gap_fill.py \\
        --food-dir ../../data/raw/2026-12-03 --kinds-dir ../../data/raw/2026-12-06 \\
        --legal-dong "../../data/raw/2026-10-12/국토교통부_전국 법정동_20260630.csv" \\
        --out ../../reports/w1_gap_fill.md

정의 (요약 — 정본은 docs/50 §7 "W1 사전 등록")
- 기준일 `as_of`: 식품 3종 세 파일 각각의 `데이터갱신시점` 최댓값 중 가장 이른 것의 서울
  날짜(`app/core/snapshot.py` AS_OF_SQL과 같은 규칙)
- 처리: 지금 `main`의 `normalize()`. 층키 `(pnu, floor)`는 둘 다 있는 기록만.
  `no_fixed_place` 기록은 뺀다. 새 종류 기록 중 개업일 > as_of는 뺀다. 폐업일 > as_of는
  as_of에 끝난 것으로 본다
- 막대(chronicle.ts): 시작 = min(개업일, as_of), 끝 = `closed_on`, 없으면 영업 중·휴업은
  as_of, 그 밖은 그리지 않는다. 끝 = min(max(끝, 시작), as_of). 개업일 미상은 그리지 않는다
- 분모: 식품 3종 보이는 기록이 2건 이상인 층키(`floor_summary.record_count ≥ 2`와 같은 셈 —
  날짜 미상 기록도 센다). 그릴 수 있는 식품 기록이 없는 층키는 빼고 수를 적는다
- 창: [그 층키 식품 3종 그릴 수 있는 기록의 가장 이른 시작, as_of]. 새 종류 막대는 창 안의
  부분만 쓴다
- 빈 기간 합: 창 안에서 어느 막대에도 덮이지 않은 31일 이상 구간들의 일수 합(chronicle.ts의
  쓸기와 같은 계산). G0 = 식품 3종 막대만, G1 = 식품 3종 + 후보 6종
- 대상 층키: 분모 중 G0 > 0. 감소율 r = (G0 − G1) / G0. 판정 지표: 대상 층키 r의 중앙값 ≥ 25%

정의 해석 (측정 전에 정함 — 화면 구현 chronicle.ts·timeline.ts에 가장 가까운 쪽)
1. 날짜는 일 번호(`date.toordinal()`)로 센다. chronicle.ts의 UTC 일 번호와 일수 차이가 같다
2. 식품 3종은 세 파일을 한 번에 정규화한다(DB 정규화 잡과 같다). 새 종류는 종류마다 따로
   정규화한다(docs/50 §7 "종류마다"). 어느 쪽이든 PNU·층·상태·날짜는 같고 `bulk_closure`만
   다르다 — 이 측정은 `bulk_closure`를 쓰지 않는다
3. `데이터갱신시점` 최댓값은 파일의 모든 행(서울 밖 행 포함)에서 잰다 — 적재 잡의
   `source_updated_max`와 같다
4. 식품 3종 기록 중 개업일 > as_of인 기록은 빼지 않는다(화면과 같다 — 막대는 as_of의 길이 0,
   분모의 기록 수에도 든다). 빼는 규칙은 새 종류에만 적혀 있다
5. 새 종류 막대가 창 시작보다 먼저 끝나면 쓰지 않는다(창 안의 부분이 없다). 창 시작 전에
   시작하면 시작을 창 시작으로 자른다. 그래서 쓸기의 첫 `covered`는 chronicle.ts처럼 막대들의
   가장 이른 시작(= 창 시작)이다
6. 새 기록을 뺀 사유는 이 순서로 하나만 센다: `no_fixed_place` → PNU 실패(층 유무와 상관없이)
   → 층 미상(PNU는 있음) → 개업일 > as_of → 그릴 수 없음(개업일 미상, 또는 폐업·등록취소·
   전출인데 끝 날짜 없음)
7. "새 기록이 하나라도 붙은 분모 층키": 창을 정한 분모 층키 중, 층키가 있고 개업일 ≤ as_of인
   새 기록(그 층 화면 이력에 보일 기록)이 하나라도 있는 층키. 그릴 수 있는지는 보지 않는다
   (참고로 그릴 수 있는 새 기록이 붙은 층키 수도 적는다)
8. 비율의 분모는 창을 정한 분모(그릴 수 있는 식품 기록이 없는 층키를 뺀 뒤)다
9. 업종별 기여: 같은 대상 층키에서 G1을 "식품 3종 + 그 업종만"으로 다시 잰 r의 중앙값
10. 중앙값은 짝수 개면 가운데 두 값의 평균. 사분위는 정렬한 값의 (n − 1)·q 위치를 선형 보간
    (numpy 기본값, `statistics.quantiles(method="inclusive")`와 같다). 모두 분수로 정확히
    계산하고 판정은 중앙값 ≥ 1/4를 분수로 비교한다
11. 관리번호가 파일 안에서 겹치는 새 종류(노래연습장업·PC방·안경업)는 관할마다 따로 매긴
    번호라 행마다 다른 기록으로 본다(T-111 내부 키 `{관할}-{관리번호}`로 겹침 0)
12. 식품 3종 관리번호가 파일 안에서 겹치면 멈춘다(적재 잡이 그 파일을 받지 않는다)
"""

import argparse
import json
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from app.address.legal_dong_file import read_file as read_legal_dong
from app.address.pnu import LegalDongIndex
from app.location.ingest.file_measure import kind_for_file
from app.location.ingest.kind_format import read_kind_file
from app.location.ingest.license_file import inspect_file, parse_source_time
from app.location.kinds import FOOD3, LicenseKind, Registry, registry
from app.location.normalize.records import LICENSE_TYPE, PARSE_VERSION, normalize
from app.location.source_columns import MGMT_NO, SOURCE_UPDATED_AT
from app.location.stats.base_rate import wilson_ci

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = REPO_ROOT / "reports" / "w1_gap_fill.md"
SEOUL = ZoneInfo("Asia/Seoul")

# ---- 사전 등록 값 (docs/50 §7 "W1 사전 등록", 측정 전에 커밋) -------------------------
MIN_GAP_DAYS = 31  # chronicle.ts `MIN_GAP_DAYS`
PASS_MEDIAN = Fraction(1, 4)  # 대상 층키 r의 중앙값 25% 이상 (2026-12-07 사용자 결정)
CANDIDATES = ("beauty", "barber", "pharmacy", "optician", "karaoke", "pc_room")  # 병원 제외
DRAWN_TO_AS_OF = frozenset({"open", "suspended"})  # timeline.ts `STATUS_BADGES`의 키
ACTION_PASS = "T-111을 계획대로 한다."
ACTION_FAIL = (
    "T-111을 줄인다 — 새 업종은 층 연대기·타임라인에 보이게만 하고(기준율 반영·"
    "업종 거르기 같은 화면 확장 없이), 바로 P2(Gate 1 공개, T-037)로 넘어간다."
)
DEFINITION_COMMIT = "T-110: W1 빈 기간 감소 사전 등록(측정 전)"
DEFINITION_AUTHORED = "2026-12-07 20:39:01 +0900"
DEFINITION_PUSHED = "2026-12-07T11:39:04Z"  # GitHub 저장소 활동 기록(branch_creation)
# 이 스크립트(정의 해석 포함)를 원천 파일로 돌리기 전에 올린 커밋
SCRIPT_COMMIT = "T-110: W1 측정 스크립트·정의 해석(원천 파일 실행 전)"
SCRIPT_AUTHORED = "2026-12-07 20:53:18 +0900"
SCRIPT_PUSHED = "2026-12-07T11:53:20Z"  # GitHub 저장소 활동 기록(push)
# 정의 커밋이 든 PR (AGENTS.md §3 — 머지 전 브랜치 해시는 인용하지 않는다)
DEFINITION_PR: int | None = 80
PR_URL = "https://github.com/leejunyoung0610/gage-navi/pull/{number}"

Bar = tuple[int, int]  # [시작, 끝] 일 번호
Key = tuple[str, str]  # (pnu, floor)


# ---- 막대와 빈 기간 (chronicle.ts와 같은 계산) -----------------------------------------


def record_end(closed_on: date | None, status: str | None, as_of: date) -> date | None:
    """timeline.ts `recordEnd`: `closed_on`, 없으면 영업 중·휴업은 기준일, 그 밖은 `None`."""
    if closed_on is not None:
        return closed_on
    return as_of if status in DRAWN_TO_AS_OF else None


def to_bar(
    opened_on: date | None, closed_on: date | None, status: str | None, as_of: date
) -> Bar | None:
    """chronicle.ts `buildChronicle`의 막대. 개업일 미상이거나 끝 날짜 미상이면 `None`."""
    end = record_end(closed_on, status, as_of)
    if opened_on is None or end is None:
        return None
    now = as_of.toordinal()
    start = min(opened_on.toordinal(), now)
    # 폐업일이 개업일보다 이른 원자료는 길이 0. 기준일 뒤의 끝은 기준일
    return start, min(max(end.toordinal(), start), now)


def clip(bar: Bar, window_start: int) -> Bar | None:
    """새 종류 막대의 창 안 부분. 창 시작 전에 끝나면 `None`.

    창은 새 종류 때문에 넓어지지 않는다.
    """
    start, end = bar
    if end < window_start:
        return None
    return max(start, window_start), end


def gap_days(bars: Iterable[Bar], window_start: int, as_of: int) -> int:
    """창 [window_start, as_of]에서 어느 막대에도 덮이지 않은 31일 이상 구간의 일수 합.

    chronicle.ts의 빈 기간 쓸기와 같다: 시작 순으로 보며 `covered`(지금까지의 가장 늦은 끝)와
    다음 시작 사이가 `MIN_GAP_DAYS`일 이상이면 빈 기간, 끝에 `as_of − covered`도 같은 기준.
    막대는 모두 창 안에 있어야 한다(`clip` 뒤).
    """
    ordered = sorted(bars)
    if any(start < window_start or end > as_of or end < start for start, end in ordered):
        raise ValueError("막대가 창 밖에 있거나 끝이 시작보다 이릅니다")
    total = 0
    covered = window_start
    for start, end in ordered:
        if start - covered >= MIN_GAP_DAYS:
            total += start - covered
        covered = max(covered, end)
    if as_of - covered >= MIN_GAP_DAYS:
        total += as_of - covered
    return total


@dataclass(frozen=True)
class FloorGaps:
    g0: int  # 식품 3종 막대만
    g1: int  # 식품 3종 + 후보 6종
    by_kind: Mapping[str, int]  # 종류 → 식품 3종 + 그 종류만


def floor_gaps(
    food_bars: Sequence[Bar], new_bars: Mapping[str, Sequence[Bar]], as_of: date
) -> FloorGaps | None:
    """층키 하나. 그릴 수 있는 식품 막대가 없으면 창을 정할 수 없어 `None`."""
    if not food_bars:
        return None
    now = as_of.toordinal()
    window_start = min(start for start, _ in food_bars)
    clipped: dict[str, list[Bar]] = {}
    for code, bars in new_bars.items():
        clipped[code] = [part for bar in bars if (part := clip(bar, window_start)) is not None]
    g0 = gap_days(food_bars, window_start, now)
    every = [bar for bars in clipped.values() for bar in bars]
    g1 = gap_days([*food_bars, *every], window_start, now)
    by_kind = {
        code: gap_days([*food_bars, *bars], window_start, now) for code, bars in clipped.items()
    }
    # 막대를 더하면 덮인 구간만 넓어진다
    if g1 > g0 or any(value > g0 for value in by_kind.values()):
        raise AssertionError("막대를 더했는데 빈 기간이 늘었습니다")
    return FloorGaps(g0=g0, g1=g1, by_kind=by_kind)


def reduction(g0: int, g1: int) -> Fraction:
    """감소율 r = (G0 − G1) / G0 (대상 층키만 — G0 > 0)."""
    if g0 <= 0:
        raise ValueError("G0 > 0인 층키만 감소율이 있습니다")
    return Fraction(g0 - g1, g0)


def quantile(values: Sequence[Fraction], q: Fraction) -> Fraction:
    """정렬한 값의 (n − 1)·q 위치를 선형 보간(numpy 기본값). q = 1/2이면 보통의 중앙값."""
    if not values:
        raise ValueError("값이 없습니다")
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    low = position.numerator // position.denominator
    rest = position - low
    if rest == 0:
        return ordered[low]
    return ordered[low] + (ordered[low + 1] - ordered[low]) * rest


def median(values: Sequence[Fraction]) -> Fraction:
    return quantile(values, Fraction(1, 2))


# ---- 기록 → 층키별 막대 ----------------------------------------------------------------


@dataclass(frozen=True)
class FoodCounts:
    records: int  # 정규화 기록(서울 행 − DV4 격리)
    no_fixed_place: int
    keyed_visible: int  # 보이는 기록 중 층키가 있는 것
    floor_keys: int  # 그 층키 수
    denominator_all: int  # 보이는 기록 2건 이상인 층키
    excluded_no_drawable: int  # 그중 그릴 수 있는 식품 기록이 없는 층키
    undrawable_on_denominator: int  # 분모 층키의 그릴 수 없는 식품 기록


@dataclass(frozen=True)
class KindCounts:
    """새 종류 하나의 기록 셈 (정의 해석 6의 순서로 사유 하나만)."""

    records: int
    no_fixed_place: int
    pnu_missing: int
    floor_missing: int
    opened_after_as_of: int
    undrawable: int
    drawable: int
    visible_on_denominator: int  # 층키가 분모(창을 정한)에 든 보이는 새 기록
    drawable_on_denominator: int


@dataclass
class Measurement:
    as_of: date
    food: FoodCounts
    kinds: dict[str, KindCounts]
    denominator: int  # 창을 정한 분모 층키
    keys_with_new: int  # 정의 해석 7
    keys_with_new_drawable: int
    targets: list[FloorGaps] = field(default_factory=list)  # G0 > 0, 층키 순서

    def r_values(self) -> list[Fraction]:
        return [reduction(item.g0, item.g1) for item in self.targets]

    def r_values_kind(self, code: str) -> list[Fraction]:
        return [reduction(item.g0, item.by_kind[code]) for item in self.targets]

    def g1_zero(self) -> int:
        return sum(item.g1 == 0 for item in self.targets)

    def median_r(self) -> Fraction:
        return median(self.r_values())

    def passed(self) -> bool:
        return self.median_r() >= PASS_MEDIAN


def _optional_date(value: object) -> date | None:
    return value if isinstance(value, date) else None


def _optional_text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _present(value: object) -> bool:
    """층키 값(PNU·층)이 있다 — 정규화 결과의 빈 값은 `None`이다."""
    return isinstance(value, str) and value != ""


@dataclass(frozen=True)
class FoodBars:
    counts: dict[Key, int]  # 층키 → 보이는 기록 수(그릴 수 없는 것 포함)
    bars: dict[Key, list[Bar]]
    records: int
    no_fixed_place: int


def food_floors(records: pd.DataFrame, as_of: date) -> FoodBars:
    """식품 3종 보이는 층키 기록의 수와 그릴 수 있는 막대."""
    counts: Counter[Key] = Counter()
    bars: dict[Key, list[Bar]] = {}
    no_fixed = 0
    for pnu, floor, fixed, status, opened, closed in zip(
        records["pnu"],
        records["floor"],
        records["no_fixed_place"],
        records["status"],
        records["opened_on"],
        records["closed_on"],
        strict=True,
    ):
        if bool(fixed):
            no_fixed += 1
            continue
        if not (_present(pnu) and _present(floor)):
            continue
        key = (str(pnu), str(floor))
        counts[key] += 1
        bar = to_bar(_optional_date(opened), _optional_date(closed), _optional_text(status), as_of)
        if bar is not None:
            bars.setdefault(key, []).append(bar)
    return FoodBars(counts=dict(counts), bars=bars, records=len(records), no_fixed_place=no_fixed)


@dataclass(frozen=True)
class KindBars:
    visible: dict[Key, int]  # 층키 → 보이는 새 기록 수(그릴 수 없는 것 포함)
    bars: dict[Key, list[Bar]]
    records: int
    no_fixed_place: int
    pnu_missing: int
    floor_missing: int
    opened_after_as_of: int
    undrawable: int


def kind_floors(records: pd.DataFrame, as_of: date) -> KindBars:
    """새 종류 한 가지의 층키별 막대와 뺀 사유 셈(정의 해석 6)."""
    visible: Counter[Key] = Counter()
    bars: dict[Key, list[Bar]] = {}
    reasons: Counter[str] = Counter()
    for pnu, floor, fixed, status, opened, closed in zip(
        records["pnu"],
        records["floor"],
        records["no_fixed_place"],
        records["status"],
        records["opened_on"],
        records["closed_on"],
        strict=True,
    ):
        opened_on = _optional_date(opened)
        if bool(fixed):
            reasons["no_fixed_place"] += 1
        elif not _present(pnu):
            reasons["pnu_missing"] += 1
        elif not _present(floor):
            reasons["floor_missing"] += 1
        elif opened_on is not None and opened_on > as_of:
            reasons["opened_after_as_of"] += 1
        else:
            key = (str(pnu), str(floor))
            visible[key] += 1
            bar = to_bar(opened_on, _optional_date(closed), _optional_text(status), as_of)
            if bar is None:
                reasons["undrawable"] += 1
            else:
                bars.setdefault(key, []).append(bar)
    return KindBars(
        visible=dict(visible),
        bars=bars,
        records=len(records),
        no_fixed_place=reasons["no_fixed_place"],
        pnu_missing=reasons["pnu_missing"],
        floor_missing=reasons["floor_missing"],
        opened_after_as_of=reasons["opened_after_as_of"],
        undrawable=reasons["undrawable"],
    )


def measure(
    food_records: pd.DataFrame, kind_records: Mapping[str, pd.DataFrame], as_of: date
) -> Measurement:
    """정규화 기록(`normalize().records`) → 측정값. 파일·DB를 읽지 않는다."""
    food = food_floors(food_records, as_of)
    per_kind = {code: kind_floors(records, as_of) for code, records in kind_records.items()}
    denominator_all = sorted(key for key, count in food.counts.items() if count >= 2)
    windowed = [key for key in denominator_all if key in food.bars]
    windowed_set = set(windowed)

    measurement = Measurement(
        as_of=as_of,
        food=FoodCounts(
            records=food.records,
            no_fixed_place=food.no_fixed_place,
            keyed_visible=sum(food.counts.values()),
            floor_keys=len(food.counts),
            denominator_all=len(denominator_all),
            excluded_no_drawable=len(denominator_all) - len(windowed),
            undrawable_on_denominator=sum(
                food.counts[key] - len(food.bars.get(key, [])) for key in denominator_all
            ),
        ),
        kinds={},
        denominator=len(windowed),
        keys_with_new=sum(
            any(key in item.visible for item in per_kind.values()) for key in windowed
        ),
        keys_with_new_drawable=sum(
            any(key in item.bars for item in per_kind.values()) for key in windowed
        ),
    )
    for code, item in per_kind.items():
        measurement.kinds[code] = KindCounts(
            records=item.records,
            no_fixed_place=item.no_fixed_place,
            pnu_missing=item.pnu_missing,
            floor_missing=item.floor_missing,
            opened_after_as_of=item.opened_after_as_of,
            undrawable=item.undrawable,
            drawable=sum(len(bars) for bars in item.bars.values()),
            visible_on_denominator=sum(
                count for key, count in item.visible.items() if key in windowed_set
            ),
            drawable_on_denominator=sum(
                len(bars) for key, bars in item.bars.items() if key in windowed_set
            ),
        )
    for key in windowed:
        new_bars = {code: item.bars.get(key, []) for code, item in per_kind.items()}
        gaps = floor_gaps(food.bars[key], new_bars, as_of)
        if gaps is not None and gaps.g0 > 0:
            measurement.targets.append(gaps)
    return measurement


# ---- 파일 읽기 --------------------------------------------------------------------------


@dataclass(frozen=True)
class SourceFile:
    label: str
    kind: LicenseKind
    rows: int
    sha256: str
    updated_max: datetime


def source_updated_max(frame: pd.DataFrame) -> datetime:
    """파일의 모든 행에서 `데이터갱신시점` 최댓값(적재 잡 `source_updated_max`와 같다)."""
    times = [time for value in frame[SOURCE_UPDATED_AT] if (time := parse_source_time(value))]
    if not times:
        raise ValueError("데이터갱신시점을 읽을 수 있는 행이 없습니다")
    return max(times)


def as_of_from(updated: Iterable[datetime]) -> date:
    """식품 3종 파일 최댓값 중 가장 이른 것의 서울 날짜(`app/core/snapshot.py`)."""
    return min(updated).astimezone(SEOUL).date()


def _label(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


def read_kind_files(
    folder: Path, codes: Sequence[str], current: Registry
) -> tuple[dict[str, pd.DataFrame], dict[str, SourceFile]]:
    """폴더에서 `codes` 종류의 파일을 하나씩 읽는다. 없거나 두 개면 멈춘다.

    그 밖의 파일(병원 등)은 읽지 않는다.
    """
    frames: dict[str, pd.DataFrame] = {}
    files: dict[str, SourceFile] = {}
    for path in sorted(folder.glob("*.csv")):
        kind = kind_for_file(path, current)
        if kind is None or kind.code not in codes:
            continue
        if kind.code in frames:
            raise ValueError(f"{folder}에 {kind.name} 파일이 두 개 있어요")
        frame = read_kind_file(path, kind)
        frames[kind.code] = frame
        files[kind.code] = SourceFile(
            label=_label(path),
            kind=kind,
            rows=len(frame),
            sha256=inspect_file(path).sha256,
            updated_max=source_updated_max(frame),
        )
    missing = [code for code in codes if code not in frames]
    if missing:
        raise ValueError(f"{folder}에 없는 종류: {', '.join(missing)}")
    return frames, files


# ---- 리포트 -----------------------------------------------------------------------------


def percent(value: Fraction, places: int = 1) -> str:
    quantum = Decimal(1).scaleb(-places)
    number = Decimal(value.numerator) * 100 / Decimal(value.denominator)
    return f"{number.quantize(quantum, rounding=ROUND_HALF_UP)}%"


def share(part: int, whole: int) -> str:
    if whole == 0:
        return "—"
    return f"{percent(Fraction(part, whole))} ({part:,} / {whole:,})"


def _decimal_percent(value: Decimal) -> str:
    return f"{(value * 100).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)}%"


def docstring_section(title: str) -> list[str]:
    """모듈 docstring에서 `title`로 시작하는 절의 본문 줄(다음 빈 줄까지)."""
    lines = (__doc__ or "").splitlines()
    start = next(index for index, line in enumerate(lines) if line.startswith(title))
    body: list[str] = []
    for line in lines[start + 1 :]:
        if not line.strip():
            break
        body.append(line)
    return body


LIMITS = (
    "- 2005년 이전 기록은 층이 덜 남아 있다(docs/10)",
    '- 식품과 새 종류 파일의 기준일이 며칠 다르다(위 "입력" 표)',
    "- 약국·안경업은 옛 지번 표기로 PNU를 못 만든 기록이 많다(T-138 뒤 DV6 실패) — 그만큼",
    "  기여가 적게 잡힌다",
    "- 정정 요청으로 숨긴 기록(`record_suppression`)은 DB에만 있어 반영하지 않았다",
)


def render(
    result: Measurement,
    *,
    food_files: Mapping[str, SourceFile],
    kind_files: Mapping[str, SourceFile],
    legal_dong: str,
    measured_on: date,
    command: str,
) -> str:
    r = result.r_values()
    n = len(r)
    med = result.median_r()
    verdict = "통과" if result.passed() else "미달"
    action = ACTION_PASS if result.passed() else ACTION_FAIL
    zero = result.g1_zero()
    low, high = wilson_ci(zero, n)
    pr = (
        f"[PR #{DEFINITION_PR}]({PR_URL.format(number=DEFINITION_PR)})"
        if DEFINITION_PR is not None
        else "이 측정과 같은 PR"
    )
    quartiles = " · ".join(percent(quantile(r, Fraction(q, 4))) for q in (1, 2, 3))
    food = result.food
    lines = [
        '# W1 빈 기간 감소 (T-110, docs/50 §7 "W1 사전 등록")',
        "",
        f"`{command}`로 만든 파일이다(`analysis/w1_gap_fill.py`, 저장소 루트 기준 경로). "
        "같은 파일이면 같은 결과가 나온다. "
        f"정규화는 `parse_version` {PARSE_VERSION}의 `normalize()`다"
        "(DB를 쓰지 않는다 — ADR-033 통계 범위 가드). 업소 이름·주소·관리번호는 적지 않는다.",
        "",
        f"- **정의 커밋**: `{DEFINITION_COMMIT}` — {pr}. "
        f"작성 시각 {DEFINITION_AUTHORED}, GitHub에 올라간 시각 {DEFINITION_PUSHED}"
        "(저장소 활동 기록 `branch_creation`). `main` 해시는 머지 뒤 후속 커밋에서 채운다"
        "(rebase 머지로 브랜치 해시가 바뀐다 — ADR-029, AGENTS.md §3)",
        f"- **측정 스크립트 커밋**(정의 해석 포함, 원천 파일로 돌리기 전): `{SCRIPT_COMMIT}` — "
        f"같은 PR. 작성 시각 {SCRIPT_AUTHORED}, GitHub에 올라간 시각 {SCRIPT_PUSHED}(`push`). "
        "그 뒤 이 스크립트는 리포트 문구(PR 번호·이 줄)만 바꿨다",
        f"- **측정 날짜**: {measured_on.isoformat()}",
        f"- **기준일 `as_of`**: {result.as_of.isoformat()}",
        "",
        "## 판정",
        "",
        f"- 대상 층키(G0 > 0) {n:,}개의 감소율 r 중앙값 **{percent(med, 2)}** "
        f"(정확한 값 {med.numerator}/{med.denominator}) — 기준 25% 이상 → **{verdict}**",
        f"- 사전 등록한 조치: {action}",
        "",
        "## 결과",
        "",
        "| 항목 | 값 |",
        "|---|---|",
        f"| 식품 3종 정규화 기록 (서울 행 − DV4 격리) | {food.records:,} |",
        f"| 그중 `no_fixed_place` (뺌) | {food.no_fixed_place:,} |",
        f"| 보이는 기록 중 층키 있음 | {food.keyed_visible:,} |",
        f"| 식품 3종 층키 | {food.floor_keys:,} |",
        f"| 보이는 기록 2건 이상 층키 | {food.denominator_all:,} |",
        f"| 그중 그릴 수 있는 식품 기록이 없어 뺀 층키 | {food.excluded_no_drawable:,} |",
        f"| **분모** (창을 정한 층키) | **{result.denominator:,}** |",
        "| 분모 층키의 그릴 수 없는 식품 기록 (막대 없음, 기록 수에는 듦) | "
        f"{food.undrawable_on_denominator:,} |",
        f"| **대상 층키** (G0 > 0) | **{n:,}** — 분모의 {share(n, result.denominator)} |",
        f"| **r 중앙값** (판정) | **{percent(med, 2)}** |",
        f"| r 사분위 (25% · 50% · 75%) | {quartiles} |",
        f"| G1 = 0이 된 대상 층키 | {share(zero, n)}, "
        f"Wilson 95% {_decimal_percent(low)} ~ {_decimal_percent(high)} |",
        "| 새 기록이 하나라도 붙은 분모 층키 (정의 해석 7) | "
        f"{share(result.keys_with_new, result.denominator)} |",
        "| 참고: 그릴 수 있는 새 기록이 붙은 분모 층키 | "
        f"{share(result.keys_with_new_drawable, result.denominator)} |",
        "",
        "### 업종별",
        "",
        "기여 = 같은 대상 층키에서 식품 3종 + 그 업종만 더했을 때의 r 중앙값(판정에 쓰지 "
        "않음). 뺀 사유는 정의 해석 6의 순서로 하나만 센다.",
        "",
        "| 종류 | 정규화 기록 | PNU 실패 | 층 미상 | 개업일 > as_of | 그릴 수 없음 | "
        "그릴 수 있음 | 분모 층키에 붙은 기록 (보이는 · 그릴 수 있는) | 기여 (r 중앙값) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for code, counts in result.kinds.items():
        name = kind_files[code].kind.name
        contribution = percent(median(result.r_values_kind(code)), 2)
        lines.append(
            f"| {name} (`{code}`) | {counts.records:,} | {counts.pnu_missing:,} | "
            f"{counts.floor_missing:,} | {counts.opened_after_as_of:,} | "
            f"{counts.undrawable:,} | {counts.drawable:,} | "
            f"{counts.visible_on_denominator:,} · {counts.drawable_on_denominator:,} | "
            f"{contribution} |"
        )
    fixed = sum(counts.no_fixed_place for counts in result.kinds.values())
    lines += [
        "",
        f"- 새 기록 중 `no_fixed_place`(뺌): {fixed:,} — 후보 6종은 등록표에 고정된 자리가 "
        "없는 업태가 없다",
        "- 식품 3종 관리번호 겹침: 없음(겹치면 스크립트가 멈춘다 — 정의 해석 12)",
        "",
        "## 입력",
        "",
        "| 파일 | 종류 | 행 | `데이터갱신시점` 최댓값 | SHA-256 |",
        "|---|---|---|---|---|",
    ]
    for files in (food_files, kind_files):
        for source in files.values():
            lines.append(
                f"| `{source.label}` | {source.kind.name} | {source.rows:,} | "
                f"{source.updated_max.isoformat(sep=' ')} | `{source.sha256}` |"
            )
    lines += [
        "",
        f"- 법정동: `{legal_dong}`",
        "- `as_of`는 식품 3종 세 파일 최댓값 중 가장 이른 것의 서울 날짜다. 새 종류 파일의 "
        "최댓값은 기준일 차이(한계)를 보이려고 적었다",
        "",
        "## 정의",
        "",
        '정본은 docs/50 §7 "W1 사전 등록"이다. 아래는 스크립트 docstring의 요약을 그대로 옮겼다.',
        "",
        *docstring_section("정의 (요약"),
        "",
        "## 정의 해석 (측정 전에 정함)",
        "",
        "문장만으로 갈리던 곳은 화면 구현(chronicle.ts·timeline.ts)에 가장 가까운 쪽으로, 숫자를 "
        "보기 전에 스크립트 docstring에 적어 두고 그대로 계산했다. 아래는 그 docstring 그대로다.",
        "",
        *docstring_section("정의 해석"),
        "",
        "## 한계",
        "",
        *LIMITS,
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="W1 빈 기간 감소 측정 (T-110, docs/50 §7)")
    parser.add_argument("--food-dir", type=Path, required=True, help="식품 3종 파일 폴더")
    parser.add_argument("--kinds-dir", type=Path, required=True, help="후보 6종 파일 폴더")
    parser.add_argument("--legal-dong", type=Path, required=True, help="법정동코드 파일")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="리포트 경로")
    parser.add_argument(
        "--measured-on",
        type=date.fromisoformat,
        default=None,
        help="리포트에 적을 측정 날짜 (기본: 오늘, 서울)",
    )
    args = parser.parse_args(argv)

    current = registry()
    food_codes = current.members(FOOD3)
    # 후보 6종은 사전 등록한 목록 그대로다. 등록표에 없거나 식품 3종이면 멈춘다
    unknown = [code for code in CANDIDATES if code not in current.codes()]
    if unknown or set(CANDIDATES) & set(food_codes):
        print(f"등록표와 후보 종류가 맞지 않아요: {', '.join(unknown)}", file=sys.stderr)
        return 1
    try:
        food_frames, food_files = read_kind_files(args.food_dir, food_codes, current)
        kind_frames, kind_files = read_kind_files(args.kinds_dir, CANDIDATES, current)
    except ValueError as exc:
        print(f"입력 확인 실패: {exc}", file=sys.stderr)
        return 1
    for code, frame in food_frames.items():
        if frame[MGMT_NO].duplicated().any():
            print(f"{food_files[code].label}: 관리번호가 겹쳐요", file=sys.stderr)
            return 1

    as_of = as_of_from(source.updated_max for source in food_files.values())
    dongs, _ = read_legal_dong(args.legal_dong)
    index = LegalDongIndex.from_rows((d.code, d.full_name, d.abolished) for d in dongs)
    food = normalize(pd.concat(food_frames.values(), ignore_index=True), index).records
    kinds = {code: normalize(kind_frames[code], index).records for code in CANDIDATES}
    if not set(food[LICENSE_TYPE]) <= set(food_codes):
        raise AssertionError("식품 3종 정규화 결과에 다른 종류가 있습니다")
    result = measure(food, kinds, as_of)
    if not result.targets:
        print("대상 층키(G0 > 0)가 없어 중앙값을 낼 수 없어요", file=sys.stderr)
        return 1

    measured_on = args.measured_on or datetime.now(SEOUL).date()
    command = (
        f"python analysis/w1_gap_fill.py --food-dir {_label(args.food_dir)} "
        f"--kinds-dir {_label(args.kinds_dir)} --legal-dong '{_label(args.legal_dong)}' "
        f"--out {_label(args.out)} --measured-on {measured_on.isoformat()}"
    )
    report = render(
        result,
        food_files=food_files,
        kind_files=kind_files,
        legal_dong=_label(args.legal_dong),
        measured_on=measured_on,
        command=command,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report, encoding="utf-8")
    summary = {
        "job": "w1_gap_fill",
        "as_of": as_of.isoformat(),
        "denominator": result.denominator,
        "targets": len(result.targets),
        "median_r": percent(result.median_r(), 2),
        "verdict": "통과" if result.passed() else "미달",
        "out": _label(args.out),
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
