"""W2 업종 이어받기 기준율 측정 (T-145) — docs/50 §7 "W2 사전 등록"의 정의 그대로.

질문: 직전 가게의 업태가 X인 자리(층키)에 새로 연 가게 중, 같은 업태 X로 연 가게(`같음`)와
다른 업태로 연 가게(`바꿈`)의 3년 내 폐업률이 다른가.
판정: 두 칸 모두 100건 이상인 직전 업태(`기타` 계열 제외) 중 Wilson 95% 구간이 겹치지 않는
업태가 5개 이상이면 통과.

정의·판정·조치는 측정 전에 커밋했다(커밋 "T-145: W2 업종 이어받기 기준율 사전 등록(측정 전)").
결과를 본 뒤에는 바꾸지 않는다. 문장만으로 갈리던 곳은 아래 "정의 해석"으로 측정 전에 정했다.

파일 → 숫자. DB를 쓰지 않는다. 같은 입력이면 같은 결과다(난수 없음). 업소 이름·주소·관리번호는
내지 않는다.

실행 (저장소 루트에서):
    cd services/api && PYTHONPATH=. uv run python ../../analysis/w2_succession.py \\
        --food-dir ../../data/raw/2026-12-03 \\
        --legal-dong "../../data/raw/2026-10-12/국토교통부_전국 법정동_20260630.csv" \\
        --out ../../reports/w2_succession.md

정의 해석 (측정 전에 정함 — 기준율 코드 `app/location/stats/base_rate.py`에 가장 가까운 쪽)
1. 직전 가게를 찾는 기록 집합은 `build_cohort`가 과거 폐업 횟수를 세는 집합과 같다: PNU가 있고
   `no_fixed_place`가 아니고 층이 있는 식품 3종 기록. 세는 폐업도 같다(상태 `closed`, 폐업일
   있음, 급증일 폐업 `bulk_closure` 제외)
2. "이 가게 개업일보다 먼저 폐업" = 폐업일 < 개업일(같은 날은 세지 않는다 — `prior_closures`와
   같다). 자기 자신은 직전 가게가 아니다
3. 폐업일이 가장 늦은 기록이 둘 이상이면 그 기록들의 업태 원문 집합을 본다. 하나면 그 업태, 둘
   이상이면 "모호". 업태가 비어 있는 기록이 섞이면 빈 값도 한 가지 업태로 센다
4. 업태 비교는 원문 문자열 그대로(앞뒤 공백도 정규화가 남긴 그대로)
5. `기타` 계열 = 원문이 정확히 `기타`이거나 `기타 `(기타 + 공백)로 시작
6. 민감도(간격 365일 이하): 이번 개업일 − 직전 가게 폐업일 ≤ 365일인 행만 같은 판정 규칙으로
   다시 센다. 판정에 쓰지 않는다
7. 칸의 비율·구간은 `wilson_ci`(Decimal) 그대로, 리포트에는 소수 첫째 자리 퍼센트로 반올림
   (ROUND_HALF_UP)해 적는다. 판정은 반올림 전 값으로 한다
"""

import argparse
import bisect
import json
import sys
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from w1_gap_fill import SourceFile, as_of_from, read_kind_files  # noqa: E402

from app.address.legal_dong_file import read_file as read_legal_dong  # noqa: E402
from app.address.pnu import LegalDongIndex  # noqa: E402
from app.location.kinds import FOOD3, registry  # noqa: E402
from app.location.normalize.records import PARSE_VERSION, normalize  # noqa: E402
from app.location.source_columns import MGMT_NO  # noqa: E402
from app.location.stats.base_rate import (  # noqa: E402
    Setting,
    build_cohort,
    cohort_to,
    surge_flags,
    wilson_ci,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = REPO_ROOT / "reports" / "w2_succession.md"
SEOUL = ZoneInfo("Asia/Seoul")

# ---- 사전 등록 값 (docs/50 §7 "W2 사전 등록", 측정 전에 커밋) -------------------------
MIN_CELL_N = 100  # 두 칸 모두 (2026-12-09 사용자 결정)
PASS_CATEGORIES = 5  # "차이 있음" 업태 수 (2026-12-09 사용자 결정)
SENSITIVITY_GAP_DAYS = 365
OTHER = "기타"
ACTION_PASS = (
    "층 화면에 '업종 이어받기 기준율'을 넣는 티켓을 연다 — 판정 업태이고 차이 있음인 층에만, "
    "두 숫자와 신뢰구간·표본 수만(높다·낮다·추천 문구 없음). docs/40을 먼저 고친다."
)
ACTION_FAIL = (
    "화면에 넣지 않는다. 결과를 리포트와 docs/50 §7 표에 적고 다음 후보(골목·건물 연대기, "
    "계약 상담용 요약)를 검토한다."
)
DEFINITION_COMMIT = "T-145: W2 업종 이어받기 기준율 사전 등록(측정 전)"
DEFINITION_AUTHORED = "2026-12-09 19:07:38 +0900"

SAME = "same"
SWITCH = "switch"


# ---- 직전 가게 ---------------------------------------------------------------------


@dataclass(frozen=True)
class Predecessor:
    kind: str  # "ok" | "none" | "ambiguous"
    category: str | None  # kind == "ok"일 때 직전 업태(빈 값이면 None)
    closed_on: date | None


def find_predecessors(
    floor_records: pd.DataFrame, not_counted: "pd.Series[bool]", targets: Sequence[int]
) -> dict[int, Predecessor]:
    """`targets`(행 이름) 기록마다 직전 가게(정의 해석 1~3).

    `floor_records`: PNU·층이 있고 `no_fixed_place`가 아닌 기록(열 `pnu, floor, status,
    opened_on, closed_on, biz_category`). `not_counted`: 세지 않는 폐업(급증일 폐업).
    """
    closures: dict[tuple[str, str], list[tuple[date, int]]] = defaultdict(list)
    for index, row in floor_records.iterrows():
        closed = row["closed_on"]
        if row["status"] != "closed" or closed is None or pd.isna(closed):
            continue
        if bool(not_counted.get(index, False)):
            continue
        closures[(row["pnu"], row["floor"])].append((_as_date(closed), int(index)))
    keys = {key: sorted(items) for key, items in closures.items()}
    dates = {key: [item[0] for item in items] for key, items in keys.items()}

    result: dict[int, Predecessor] = {}
    for index in targets:
        row = floor_records.loc[index]
        opened = row["opened_on"]
        key = (row["pnu"], row["floor"])
        if opened is None or pd.isna(opened) or key not in keys:
            result[index] = Predecessor("none", None, None)
            continue
        opened_day = _as_date(opened)
        # 폐업일 < 개업일 (같은 날은 세지 않는다), 자기 자신 제외
        stop = bisect.bisect_left(dates[key], opened_day)
        earlier = [item for item in keys[key][:stop] if item[1] != index]
        if not earlier:
            result[index] = Predecessor("none", None, None)
            continue
        latest = earlier[-1][0]
        categories = {
            _category(floor_records.loc[other, "biz_category"])
            for day, other in earlier
            if day == latest
        }
        if len(categories) > 1:
            result[index] = Predecessor("ambiguous", None, latest)
        else:
            result[index] = Predecessor("ok", next(iter(categories)), latest)
    return result


def _as_date(value: object) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return pd.Timestamp(value).date()  # type: ignore[arg-type]


def _category(value: object) -> str | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value)
    return text if text != "" else None


def is_other(category: str) -> bool:
    """정의 해석 5: `기타` 계열."""
    return category == OTHER or category.startswith(OTHER + " ")


# ---- 칸과 판정 ---------------------------------------------------------------------


@dataclass(frozen=True)
class Cell:
    n: int
    events: int
    rate: Decimal
    ci_low: Decimal
    ci_high: Decimal


def cell(events: int, n: int) -> Cell | None:
    if n == 0:
        return None
    low, high = wilson_ci(events, n)
    return Cell(n, events, Decimal(events) / Decimal(n), low, high)


@dataclass(frozen=True)
class CategoryRow:
    category: str
    same: Cell | None
    switch: Cell | None
    eligible: bool  # 판정 업태 (두 칸 n ≥ 100, 기타 계열 아님)
    differs: bool  # 판정 업태이고 구간이 겹치지 않음
    direction: str | None  # "같음이 높음" | "같음이 낮음" (차이 있음일 때만)


def judge_category(category: str, same: Cell | None, switch: Cell | None) -> CategoryRow:
    eligible = (
        not is_other(category)
        and same is not None
        and switch is not None
        and same.n >= MIN_CELL_N
        and switch.n >= MIN_CELL_N
    )
    differs = False
    direction = None
    if eligible and same is not None and switch is not None:
        if same.ci_low > switch.ci_high:
            differs, direction = True, "같음이 높음"
        elif switch.ci_low > same.ci_high:
            differs, direction = True, "같음이 낮음"
    return CategoryRow(category, same, switch, eligible, differs, direction)


@dataclass(frozen=True)
class Judgement:
    rows: list[CategoryRow]
    pooled_same: Cell | None
    pooled_switch: Cell | None

    @property
    def eligible(self) -> list[CategoryRow]:
        return [row for row in self.rows if row.eligible]

    @property
    def differing(self) -> list[CategoryRow]:
        return [row for row in self.rows if row.differs]

    @property
    def passed(self) -> bool:
        return len(self.differing) >= PASS_CATEGORIES


def judge(pairs: pd.DataFrame) -> Judgement:
    """`pairs`(열 `pred_category, same, event`) → 업태별 칸·판정. 업태는 코드 포인트 순."""
    rows = []
    for category in sorted(pairs["pred_category"].unique()):
        part = pairs[pairs["pred_category"] == category]
        cells = {}
        for flag, name in ((True, SAME), (False, SWITCH)):
            sub = part[part["same"] == flag]
            cells[name] = cell(int(sub["event"].sum()), len(sub))
        rows.append(judge_category(str(category), cells[SAME], cells[SWITCH]))
    same_all = pairs[pairs["same"]]
    switch_all = pairs[~pairs["same"]]
    return Judgement(
        rows=rows,
        pooled_same=cell(int(same_all["event"].sum()), len(same_all)),
        pooled_switch=cell(int(switch_all["event"].sum()), len(switch_all)),
    )


# ---- 측정 ------------------------------------------------------------------------


@dataclass(frozen=True)
class Measurement:
    as_of: date
    last_opened: date
    cohort: int
    no_predecessor: int
    ambiguous: int
    blank_category: int  # 직전 또는 이번 업태가 비어 있음
    pairs: int
    main: Judgement
    sensitivity: Judgement
    sensitivity_pairs: int


def stats_records(normalized: pd.DataFrame) -> pd.DataFrame:
    """정규화 기록 → `build_cohort` 입력 열. 기본 설정은 미갱신 표시를 쓰지 않는다(False)."""
    records = normalized.reset_index(drop=True).copy()
    records["id"] = records.index
    records["stale_suspect"] = False
    records["stale_area_match"] = False
    records["suppressed"] = False
    return records


def measure(records: pd.DataFrame, as_of: date) -> Measurement:
    """`stats_records()`가 만든 기록 → 측정값. 파일·DB를 읽지 않는다."""
    setting = Setting()
    last_opened = cohort_to(as_of)
    cohort = build_cohort(records, setting, last_opened)
    surge = surge_flags(records, setting.bulk_exclusion)
    fixed = records[records["pnu"].notna() & ~records["no_fixed_place"].astype(bool)]
    floor_records = fixed[fixed["floor"].notna()]
    preds = find_predecessors(floor_records, surge, list(cohort.index))

    rows = []
    no_pred = ambiguous = blank = 0
    for index, item in cohort.iterrows():
        pred = preds[int(index)]  # type: ignore[call-overload]
        if pred.kind == "none":
            no_pred += 1
            continue
        if pred.kind == "ambiguous":
            ambiguous += 1
            continue
        own = _category(item["biz_category"])
        if pred.category is None or own is None:
            blank += 1
            continue
        opened = pd.Timestamp(item["opened_on"]).date()
        gap = (opened - pred.closed_on).days if pred.closed_on is not None else None
        rows.append(
            {
                "pred_category": pred.category,
                "same": own == pred.category,
                "event": bool(item["event"]),
                "gap_days": gap,
            }
        )
    pairs = pd.DataFrame(rows, columns=["pred_category", "same", "event", "gap_days"])
    near = pairs[pairs["gap_days"] <= SENSITIVITY_GAP_DAYS]
    return Measurement(
        as_of=as_of,
        last_opened=last_opened,
        cohort=len(cohort),
        no_predecessor=no_pred,
        ambiguous=ambiguous,
        blank_category=blank,
        pairs=len(pairs),
        main=judge(pairs),
        sensitivity=judge(near),
        sensitivity_pairs=len(near),
    )


# ---- 리포트 -----------------------------------------------------------------------


def pct(value: Decimal) -> str:
    return f"{(value * 100).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)}%"


def fmt_cell(value: Cell | None) -> str:
    if value is None:
        return "—"
    return (
        f"{pct(value.rate)} ({value.events:,} / {value.n:,}, "
        f"{pct(value.ci_low)}~{pct(value.ci_high)})"
    )


def render(
    result: Measurement,
    *,
    food_files: Mapping[str, SourceFile],
    legal_dong: str,
    measured_on: date,
    command: str,
) -> str:
    main = result.main
    verdict = "통과" if main.passed else "미달"
    lines = [
        "# W2 업종 이어받기 기준율 (T-145)",
        "",
        f"- **판정: {verdict}** — 차이 있음 업태 {len(main.differing)}개"
        f" (통과 조건 {PASS_CATEGORIES}개 이상), 판정 업태 {len(main.eligible)}개",
        f"- 조치: {ACTION_PASS if main.passed else ACTION_FAIL}",
        f'- 정의 커밋: "{DEFINITION_COMMIT}" ({DEFINITION_AUTHORED}) — docs/50 §7 "W2 사전 등록"',
        f"- 측정 날짜: {measured_on.isoformat()}, 기준일 {result.as_of.isoformat()},"
        f" 코호트 개업일 2005-01-01 ~ {result.last_opened.isoformat()}",
        f"- 정규화: `parse_version` {PARSE_VERSION}의 `normalize()`, 기준율 기본 설정 코호트",
        "",
        "## 입력",
        "",
        "| 파일 | 행 | 데이터 기준(최댓값) | SHA-256 |",
        "|---|---|---|---|",
    ]
    for source in food_files.values():
        lines.append(
            f"| `{source.label}` | {source.rows:,} | "
            f"{source.updated_max.astimezone(SEOUL):%Y-%m-%d %H:%M:%S} | `{source.sha256[:16]}…` |"
        )
    lines += [
        f"| `{legal_dong}` (법정동) | | | |",
        "",
        "## 코호트와 짝",
        "",
        f"- 기준율 기본 코호트: {result.cohort:,}건",
        f"- 직전 가게 없음(과거 폐업 0): {result.no_predecessor:,}건",
        f"- 직전 가게 모호(같은 날 폐업한 기록들의 업태가 다름): {result.ambiguous:,}건",
        f"- 직전 또는 이번 업태가 비어 있음: {result.blank_category:,}건",
        f"- 짝(비교에 쓴 행): {result.pairs:,}건",
        "",
        "## 서울 전체 (참고 — 판정에 쓰지 않음)",
        "",
        "| 칸 | 3년 내 폐업률 (사건 / n, Wilson 95%) |",
        "|---|---|",
        f"| 같음 (직전과 같은 업태) | {fmt_cell(main.pooled_same)} |",
        f"| 바꿈 (직전과 다른 업태) | {fmt_cell(main.pooled_switch)} |",
        "",
        "## 직전 업태별",
        "",
        "판정 업태 = 두 칸 모두 n ≥ 100이고 `기타` 계열이 아닌 업태."
        " 차이 있음 = 두 구간이 겹치지 않음."
        " 업태 순서는 이름의 코드 포인트 순(순위 아님).",
        "",
        "| 직전 업태 | 같음 | 바꿈 | 판정 업태 | 차이 있음 |",
        "|---|---|---|---|---|",
    ]
    for row in main.rows:
        lines.append(
            f"| {row.category} | {fmt_cell(row.same)} | {fmt_cell(row.switch)} | "
            f"{'예' if row.eligible else ''} | {row.direction or ''} |"
        )
    sens = result.sensitivity
    lines += [
        "",
        f"## 민감도 — 직전 폐업 뒤 365일 안에 연 가게만 (참고, 짝 {result.sensitivity_pairs:,}건)",
        "",
        f"- 차이 있음 업태 {len(sens.differing)}개, 판정 업태 {len(sens.eligible)}개"
        f" (같은 판정 규칙이면 {'통과' if sens.passed else '미달'})",
        f"- 서울 전체: 같음 {fmt_cell(sens.pooled_same)} / 바꿈 {fmt_cell(sens.pooled_switch)}",
        "",
        "## 한계",
        "",
        "- 인허가 식품 3종 밖 가게(편의점·반찬가게 등)가 사이에 있었으면"
        " '직전 가게'가 실제 직전이 아닐 수 있다"
        "(W1: 새 업종 6종을 더해도 빈 기간 감소율 중앙값 0.00%)",
        "- 한 층에 여러 가게가 함께 있는 층에서는 직전 가게가 이웃 호실 가게일 수 있다",
        "- 업태 원문은 2015년 무렵 분류가 바뀐 흔적이 있다(docs/10 §7.6)",
        "- 정정 요청으로 숨긴 기록은 반영하지 않았다(DB에만 있다)",
        "- 기술 통계다. 같은 업태로 들어간 것이 폐업의 원인이라고 말하지 않는다",
        "",
        "## 재현",
        "",
        "```",
        command,
        "```",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="W2 업종 이어받기 기준율 (T-145, docs/50 §7)")
    parser.add_argument("--food-dir", type=Path, required=True, help="식품 3종 파일 폴더")
    parser.add_argument("--legal-dong", type=Path, required=True, help="법정동코드 파일")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="리포트 경로")
    parser.add_argument("--measured-on", type=date.fromisoformat, default=None)
    args = parser.parse_args(argv)

    current = registry()
    food_codes = current.members(FOOD3)
    try:
        food_frames, food_files = read_kind_files(args.food_dir, food_codes, current)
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
    normalized = normalize(pd.concat(food_frames.values(), ignore_index=True), index).records
    result = measure(stats_records(normalized), as_of)

    measured_on = args.measured_on or datetime.now(SEOUL).date()
    command = (
        f"python analysis/w2_succession.py --food-dir {_rel(args.food_dir)} "
        f"--legal-dong '{_rel(args.legal_dong)}' --out {_rel(args.out)} "
        f"--measured-on {measured_on.isoformat()}"
    )
    report = render(
        result,
        food_files=food_files,
        legal_dong=_rel(args.legal_dong),
        measured_on=measured_on,
        command=command,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report, encoding="utf-8")
    print(
        json.dumps(
            {
                "job": "w2_succession",
                "as_of": as_of.isoformat(),
                "pairs": result.pairs,
                "eligible": len(result.main.eligible),
                "differing": len(result.main.differing),
                "passed": result.main.passed,
            },
            ensure_ascii=False,
        )
    )
    return 0


def _rel(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


if __name__ == "__main__":
    raise SystemExit(main())
