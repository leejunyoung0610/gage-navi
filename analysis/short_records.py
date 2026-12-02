"""짧은 기록 민감도 분석 (T-126, 2026-12-02) — 사후 민감도 분석, 공식 수치 아님.

30일 기준은 T-109 면적 미상 조사(`area_unknown.py`) 결과를 본 뒤 고른 값이다. 정의(docs/10 §7.2)·
`method_version`·`base_rate`·모형 카드·화면을 바꾸지 않는다. 결과는 `reports/short_records.md`.

짧은 기록 = 층키 기록 집합 `F` 중 `status='closed'`이고 `closed_on − opened_on ≤ N일`인 기록.

집계만 출력한다(상호·주소·관리번호 없음). 파이프라인(jobs.normalize → jobs.build_history)이 채운
로컬 DB를 읽고, 코호트·과거 폐업 횟수는 통계 잡과 같은 함수(`build_cohort`, `prior_closures`)로
만든다.

자체 검사: 짧은 기록 집합을 비우면 S1·S2가 `reports/base_rates.md`의 기본 설정 기준율과 같아야 한다.
다르면 표를 내지 않고 종료 코드 1로 끝난다.

실행 (저장소 루트에서):
    cd services/api && PYTHONPATH=. uv run --env-file ../../.env \
        python ../../analysis/short_records.py > ../../analysis/short_records.out.txt
"""

import asyncio
import math
import os
import sys
from datetime import date
from pathlib import Path

import pandas as pd
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.location.history.build import prior_closures, statistical
from app.location.stats.base_rate import (
    BUCKETS,
    Setting,
    bucket_rates,
    build_cohort,
    cohort_to,
    separated,
    surge_flags,
)
from app.location.stats.card import BucketOut, bucket_out
from app.location.stats.floor_scale import scale_at_open
from app.location.stats.job import _COLUMNS, _RECORDS, default_as_of

DISTRIBUTION_DAYS = (30, 90, 180)  # 분포용
SENSITIVITY_DAYS = 30  # 민감도 재계산용 — 결과를 본 뒤 고른 값
TOP_SHARE = 0.01  # 몰린 정도: 상위 1% 층키
REGISTERED = Path(__file__).resolve().parent.parent / "reports" / "base_rates.md"
SCALE_LABELS = {"single": "단독", "small": "소형 복수", "large": "대형", "unknown": "미상"}


def pct(part: float, whole: float) -> str:
    return "-" if whole == 0 else f"{part / whole * 100:.2f}%"


def rate_pct(value: object) -> str:
    """`reports/base_rates.md`와 같은 표기 (소수 4자리 반올림 → 백분율 2자리)."""
    return f"{float(str(value)) * 100:.2f}%"


def registered_rates(path: Path) -> dict[str, tuple[int, int, str, str, str]]:
    """`reports/base_rates.md` 기본 설정 기준율 표: 버킷 → (n, 사건, 비율, 하한, 상한)."""
    body = path.read_text(encoding="utf-8").split("## 기본 설정의 기준율 (서울 전체)", 1)[1]
    body = body.split("\n## ", 1)[0]
    rows: dict[str, tuple[int, int, str, str, str]] = {}
    for line in body.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 5 and cells[0] in BUCKETS:
            low, high = cells[4].split("~")
            rows[cells[0]] = (
                int(cells[1].replace(",", "")),
                int(cells[2].replace(",", "")),
                cells[3],
                low,
                high,
            )
    if tuple(rows) != BUCKETS:
        raise SystemExit(f"등록된 값 표를 읽지 못했어요: {path} → {sorted(rows)}")
    return rows


def as_registered(rate: BucketOut) -> tuple[int, int, str, str, str]:
    return (rate.n, rate.events, rate_pct(rate.rate), rate_pct(rate.ci[0]), rate_pct(rate.ci[1]))


def short_flags(floor_records: pd.DataFrame, days: int) -> "pd.Series[bool]":
    """`F`의 기록마다: 짧은 기록인가 (폐업, `closed_on − opened_on ≤ days`)."""
    opened = pd.to_datetime(floor_records["opened_on"], errors="coerce")
    closed = pd.to_datetime(floor_records["closed_on"], errors="coerce")
    tenure = (closed - opened).dt.days
    return ((floor_records["status"] == "closed") & (tenure <= days)).fillna(False).astype(bool)


def scenario(
    records: pd.DataFrame,
    floor_records: pd.DataFrame,
    short: "pd.Series[bool]",
    as_of: date,
    *,
    drop_from_cohort: bool,
) -> tuple[pd.DataFrame, list[BucketOut]]:
    """S1(`drop_from_cohort=False`)·S2(`True`): 기본 설정 코호트, 짧은 기록의 폐업은 세지 않는다."""
    setting = Setting()
    cohort = build_cohort(records, setting, cohort_to(as_of))
    surge = surge_flags(records, setting.bulk_exclusion)[floor_records.index]
    prior = prior_closures(floor_records, surge | short)
    cohort = cohort.assign(prior=prior[cohort.index])
    if drop_from_cohort:
        cohort = cohort[~short[cohort.index]]
    return cohort, [bucket_out(rate) for rate in bucket_rates(cohort)]


def self_check(records: pd.DataFrame, floor_records: pd.DataFrame, as_of: date) -> None:
    """짧은 기록 집합을 비우면 S1·S2 = 등록된 값 (버킷 n·사건 수·비율·구간 모두)."""
    registered = registered_rates(REGISTERED)
    empty = pd.Series(False, index=floor_records.index)
    for name, drop in (("S1", False), ("S2", True)):
        _, rates = scenario(records, floor_records, empty, as_of, drop_from_cohort=drop)
        got = {rate.bucket: as_registered(rate) for rate in rates}
        if got != registered:
            print(f"자체 검사 실패: 짧은 기록을 비운 {name} ≠ {REGISTERED.name}", file=sys.stderr)
            print(f"  계산 {got}\n  등록 {registered}", file=sys.stderr)
            raise SystemExit(1)
    print(
        f"자체 검사 통과: 짧은 기록 집합을 비우면 S1·S2의 버킷 n·사건 수·비율·Wilson 구간이 "
        f"`reports/{REGISTERED.name}` 기본 설정 표와 같다"
    )


def section_counts(
    floor_records: pd.DataFrame, cohort: pd.DataFrame
) -> dict[int, "pd.Series[bool]"]:
    print("\n## 1. 짧은 기록의 수와 비율")
    flags = {days: short_flags(floor_records, days) for days in DISTRIBUTION_DAYS}
    closed_f = (floor_records["status"] == "closed").sum()
    closed_c = (cohort["tenure_days"].notna()).sum()
    print(
        "\n| 기준 | 전체 | 폐업 기록 | " + " | ".join(f"≤{d}일" for d in DISTRIBUTION_DAYS) + " |"
    )
    print("|---|---|---|" + "---|" * len(DISTRIBUTION_DAYS))
    for name, base, closed in (
        ("층키 기록 집합 `F`", floor_records.index, closed_f),
        ("기준율 코호트(기본 설정)", cohort.index, closed_c),
    ):
        cells = []
        for days in DISTRIBUTION_DAYS:
            count = int(flags[days][base].sum())
            cells.append(f"{count:,} ({pct(count, len(base))})")
        print(f"| {name} | {len(base):,} | {closed:,} | " + " | ".join(cells) + " |")
    print("\n괄호 = 그 기준의 전체 기록 중 비율")

    print("\n### 개업연도별 (`F`, 개업연도 2005년 이전은 한 줄로)")
    opened = pd.to_datetime(floor_records["opened_on"], errors="coerce")
    year = opened.dt.year
    label = year.where(year >= 2005).astype("Int64").astype(str).where(year >= 2005, "2004 이전")
    label = label.where(opened.notna(), "개업일 없음")
    in_cohort = pd.Series(floor_records.index.isin(cohort.index), index=floor_records.index)
    header = " | ".join(f"≤{d}일" for d in DISTRIBUTION_DAYS)
    print(f"\n| 개업연도 | `F` n | {header} | 코호트 n | 코호트 ≤30일 |")
    print("|---|---|" + "---|" * len(DISTRIBUTION_DAYS) + "---|---|")
    order = ["2004 이전"] + sorted(v for v in label.unique() if v.isdigit()) + ["개업일 없음"]
    for value in order:
        rows = label == value
        n = int(rows.sum())
        if n == 0:
            continue
        cells = " | ".join(
            f"{int(flags[d][rows].sum()):,} ({pct(flags[d][rows].sum(), n)})"
            for d in DISTRIBUTION_DAYS
        )
        c_rows = rows & in_cohort
        c_n = int(c_rows.sum())
        c_short = int(flags[SENSITIVITY_DAYS][c_rows].sum())
        c_cell = f"{c_short:,} ({pct(c_short, c_n)})" if c_n else "-"
        print(f"| {value} | {n:,} | {cells} | {c_n:,} | {c_cell} |")
    return flags


def section_concentration(
    records: pd.DataFrame, floor_records: pd.DataFrame, short: "pd.Series[bool]", as_of: date
) -> None:
    print(f"\n## 2. 몰린 정도 (짧은 기록 = ≤{SENSITIVITY_DAYS}일)")
    per_key = short.groupby([floor_records["pnu"], floor_records["floor"]]).sum()
    ordered = per_key.sort_values(ascending=False, kind="stable")
    total = int(ordered.sum())
    keys = len(ordered)
    with_short = int((ordered > 0).sum())
    print(
        f"\n층키 {keys:,}개 중 짧은 기록이 1건 이상인 층키 {with_short:,}개 "
        f"({pct(with_short, keys)})"
    )
    print("\n| 줄 세운 범위 | 층키 수 | 짧은 기록 | 전체 짧은 기록 중 |")
    print("|---|---|---|---|")
    for name, base in (("전체 층키", keys), ("짧은 기록이 있는 층키", with_short)):
        top = math.ceil(base * TOP_SHARE)
        got = int(ordered.iloc[:top].sum())
        print(f"| {name}의 상위 1% | {top:,} | {got:,} | {pct(got, total)} |")
    top_keys = ordered.iloc[: math.ceil(keys * TOP_SHARE)]
    print(
        f"\n전체 층키 상위 1%의 층키당 짧은 기록: 최소 {int(top_keys.min()):,}건, "
        f"중앙값 {top_keys.median():.0f}건, 최대 {int(top_keys.max()):,}건"
    )

    print("\n### 층 규모별 (개업일까지의 이력으로 센 `max_concurrent_at_open`, `F`)")
    scale = scale_at_open(records, as_of).reindex(floor_records.index).fillna("unknown")
    print("\n| 층 규모 | `F` 전체 | 비중 | 짧은 기록 | 비중 | 규모 안의 짧은 기록 비율 |")
    print("|---|---|---|---|---|---|")
    for key, name in SCALE_LABELS.items():
        rows = scale == key
        n, s = int(rows.sum()), int(short[rows].sum())
        if n == 0:
            continue
        print(f"| {name} | {n:,} | {pct(n, len(scale))} | {s:,} | {pct(s, total)} | {pct(s, n)} |")
    print("\n미상 = 개업일이 없어 층 규모를 세지 않은 기록")


def section_sensitivity(
    records: pd.DataFrame, floor_records: pd.DataFrame, short: "pd.Series[bool]", as_of: date
) -> None:
    print(f"\n## 3. 기준율 다시 계산 (기본 설정, 서울 전체, 짧은 기록 = ≤{SENSITIVITY_DAYS}일)")
    registered = registered_rates(REGISTERED)
    for name, drop, note in (
        ("S1", False, "과거 폐업 횟수에서 짧은 기록의 폐업을 세지 않는다. 코호트는 그대로"),
        ("S2", True, "S1에 더해 코호트에서도 짧은 기록을 뺀다"),
    ):
        cohort, rates = scenario(records, floor_records, short, as_of, drop_from_cohort=drop)
        events = int(cohort["event"].sum())
        print(f"\n### {name} — {note}")
        print(f"\n코호트 {len(cohort):,}건, 3년 내 폐업률 {pct(events, len(cohort))}")
        print(
            "\n| 과거 폐업 | 등록된 n | n | 3년 내 폐업 | 등록된 값 | 3년 내 폐업률 | 차이 "
            "| Wilson 95% | 등록된 Wilson 95% |"
        )
        print("|---|---|---|---|---|---|---|---|---|")
        for rate in rates:
            reg_n, _, reg_rate, reg_low, reg_high = registered[rate.bucket]
            diff = (float(str(rate.rate)) - float(reg_rate.rstrip("%")) / 100) * 100
            print(
                f"| {rate.bucket} | {reg_n:,} | {rate.n:,} | {rate.events:,} | {reg_rate} | "
                f"{rate_pct(rate.rate)} | {diff:+.2f}%p | "
                f"{rate_pct(rate.ci[0])}~{rate_pct(rate.ci[1])} | {reg_low}~{reg_high} |"
            )
        full = bucket_rates(cohort)
        print(f"\n판정 (a) `4+` 하한 > `0` 상한: {'참' if separated(full) else '거짓'}")
    print("\n차이 = 반올림한 비율끼리의 차")

    # 참고(할 일 3 밖): 화면 기준율 카드가 쓰는 층 규모별 값(docs/10 §7.3)에서 S1·S2
    print("\n### 참고: 층 규모별 `0`·`4+` 버킷 (화면 카드가 쓰는 규모별 기준율, 서울 전체)")
    scale = scale_at_open(records, as_of)
    print("\n| 층 규모 | 계산 | 코호트 n | `0` 버킷 (n) | `4+` 버킷 (n) | (a) |")
    print("|---|---|---|---|---|---|")
    empty = pd.Series(False, index=floor_records.index)
    for key in ("single", "small", "large"):
        for name, flags, drop in (
            ("짧은 기록 그대로", empty, False),
            ("S1", short, False),
            ("S2", short, True),
        ):
            cohort, _ = scenario(records, floor_records, flags, as_of, drop_from_cohort=drop)
            part = cohort[scale[cohort.index] == key]
            rates = bucket_rates(part)
            by_bucket = {rate.bucket: bucket_out(rate) for rate in rates}
            cells = [
                f"{rate_pct(by_bucket[b].rate)} ({by_bucket[b].n:,})" if b in by_bucket else "-"
                for b in ("0", "4+")
            ]
            judged = "참" if separated(rates) else "거짓"
            print(
                f"| {SCALE_LABELS[key]} | {name} | {len(part):,} | {cells[0]} | {cells[1]} "
                f"| {judged} |"
            )
    print(
        "\n층 규모는 짧은 기록을 빼지 않고 센 값 그대로다. 대형은 판정 (b)가 깨져 화면에 카드를 "
        "보여 주지 않는다(docs/10 §7.3) — 비교용으로만 싣는다"
    )


async def main() -> None:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    async with engine.connect() as conn:
        as_of = await default_as_of(conn)
        records = pd.DataFrame((await conn.execute(text(_RECORDS))).all(), columns=list(_COLUMNS))
    await engine.dispose()

    floor_records = statistical(records[records["pnu"].notna()])
    cohort = build_cohort(records, Setting(), cohort_to(as_of))
    print("# 짧은 기록 민감도 분석 (T-126) — 사후 민감도 분석, 공식 수치 아님")
    print(
        f"\n기준일 {as_of}, `F` {len(floor_records):,}건, "
        f"기준율 코호트 {len(cohort):,}건 (기본 설정, ~{cohort_to(as_of)} 개업)"
    )
    self_check(records, floor_records, as_of)
    flags = section_counts(floor_records, cohort)
    short = flags[SENSITIVITY_DAYS]
    section_concentration(records, floor_records, short, as_of)
    section_sensitivity(records, floor_records, short, as_of)


asyncio.run(main())
