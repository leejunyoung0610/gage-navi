"""업종별 지표 보고서 (T-119, docs/10 §7.6) — 공식 값과 짧은 기록 민감도(사후, 공식 수치 아님).

공식 값은 `jobs.compute_base_rates`가 저장한 모형 카드 `by_biz_category`와 `/stats/biz-categories`의
셈 SQL이다. 이 스크립트는 그 값을 읽어 표로 옮기고, 짧은 기록(`status='closed'`이고
`closed_on − opened_on ≤ 30일`)을 뺀 민감도(S1·S2, T-126과 같은 방식)를 계산한다.
30일은 T-126에서 결과를 본 뒤 고른 값이다.

- S1: 과거 폐업 횟수에서 짧은 기록의 폐업을 세지 않는다. 업종별 지표는 과거 폐업 버킷을 쓰지 않으므로
  정의상 공식 값과 같다 — 같은지 확인만 한다
- S2: 코호트(폐업률·생존 분석 모두)에서 짧은 기록을 뺀다. 층 규모·뺄 규모(`holds`)는 공식 계산 그대로

자체 검사: 같은 함수로 다시 센 공식 값이 모형 카드 `by_biz_category`와 같아야 한다. 다르면 종료 코드 1.
집계만 출력한다(상호·주소·관리번호 없음). 표 순서는 응답(칩) 순서다 — 폐업률 순이 아니다.

실행 (저장소 루트에서):
    cd services/api && PYTHONPATH=. uv run --env-file ../../.env \\
        python ../../analysis/biz_category_stats.py > ../../analysis/biz_category_stats.out.txt
"""

import asyncio
import os
import sys
from decimal import Decimal

import pandas as pd
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.location.places.queries import PlaceReader
from app.location.stats.biz_category import (
    BizCategoriesOut,
    biz_category_stats,
    excluded_scales,
    rate_cohort,
    survival_cohort,
)
from app.location.stats.biz_router import _COUNTS, Snapshot, assemble, recent_from
from app.location.stats.card import ModelCardPayload
from app.location.stats.floor_scale import scale_at_open
from app.location.stats.job import _COLUMNS, _RECORDS, default_as_of
from app.location.stats.regions_router import _LATEST_CARD, _REGION_NAMES

SHORT_DAYS = 30  # T-126에서 결과를 본 뒤 고른 값


def pct(value: Decimal | None) -> str:
    return "-" if value is None else f"{float(value) * 100:.2f}%"


def ym(days: int | None) -> str:
    if days is None:
        return "-"
    months = days * 48 // 1461
    return f"{months // 12}년 {months % 12}개월"


def short_flags(frame: pd.DataFrame, records: pd.DataFrame) -> "pd.Series[bool]":
    rows = records.loc[frame.index]
    opened = pd.to_datetime(rows["opened_on"], errors="coerce")
    closed = pd.to_datetime(rows["closed_on"], errors="coerce")
    tenure = (closed - opened).dt.days
    return ((rows["status"] == "closed") & (tenure <= SHORT_DAYS)).fillna(False).astype(bool)


async def load() -> tuple[pd.DataFrame, object, ModelCardPayload, tuple[str, object], Snapshot]:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as conn:
            as_of = await default_as_of(conn)
            records = pd.DataFrame(
                (await conn.execute(text(_RECORDS))).all(), columns=list(_COLUMNS)
            )
            card_row = (await conn.execute(text(_LATEST_CARD))).one()
            codes = sorted({str(c) for c, _ in await conn.execute(text(_REGION_NAMES))})
            data_as_of = await PlaceReader(conn).as_of()
            assert data_as_of is not None
            rows = await conn.execute(text(_COUNTS), {"recent_from": recent_from(data_as_of)})
            counts = [(str(r[0]), str(r[1]), int(r[2]), int(r[3]), int(r[4])) for r in rows]
    finally:
        await engine.dispose()
    card = ModelCardPayload.model_validate(card_row[1])
    snapshot = Snapshot((str(card_row[0]), card_row[1]), codes, data_as_of, counts)
    return records, as_of, card, (str(card_row[0]), card_row[1]), snapshot


def survival_cell(stats: BizCategoriesOut, name: str) -> str:
    row = next((c for c in stats.categories if c.biz_category == name), None)
    if row is None:
        return "-"
    s = row.survival
    if s.median_days is None:
        return f"n {s.n:,}, 미도달"
    return f"n {s.n:,}, {s.median_days:,}일"


def rate_cell(stats: BizCategoriesOut, name: str) -> str:
    row = next((c for c in stats.categories if c.biz_category == name), None)
    return "-" if row is None else f"n {row.closure_rate.n:,}, {pct(row.closure_rate.rate)}"


def main() -> int:
    records, as_of, card, _, snapshot = asyncio.run(load())
    official = card.by_biz_category
    if official is None or card.by_floor_scale is None:
        print("모형 카드에 by_biz_category가 없어요. jobs.compute_base_rates를 먼저 실행하세요.")
        return 1
    holds = {name: scale.holds for name, scale in card.by_floor_scale}
    scale = scale_at_open(records, as_of)  # type: ignore[arg-type]
    rates = rate_cohort(records, as_of, scale, holds)  # type: ignore[arg-type]
    survival = survival_cohort(records, as_of, scale, holds)  # type: ignore[arg-type]
    again = biz_category_stats(rates, survival, excluded_scales(holds))
    if again != official:
        print(
            "자체 검사 실패: 다시 센 공식 값이 모형 카드 by_biz_category와 달라요", file=sys.stderr
        )
        return 1
    print("자체 검사 통과: 같은 함수로 다시 센 공식 값 = 모형 카드 `by_biz_category`")
    print("S1 = 공식 값: True (과거 폐업 버킷을 쓰지 않아 코호트·사건·시간이 같다)")
    s2 = biz_category_stats(
        rates[~short_flags(rates, records)],
        survival[~short_flags(survival, records)],
        excluded_scales(holds),
    )

    data = assemble(snapshot)
    print(f"\n기준일 {as_of}, 모형 카드 {card.data.snapshot_label}, 데이터 기준일 {snapshot.as_of}")
    print(f"뺀 층 규모(holds = false): {official.excluded_floor_scales}")
    print(
        f"폐업률 코호트 {len(rates):,}건 (= by_region 서울 n: {card.by_region.seoul.n if card.by_region else '-'})"
    )
    print(
        f"생존 분석 코호트 {len(survival):,}건, 뺀 기록: 폐업일 없음 "
        f"{sum(c.survival.dropped_no_close_date for c in official.categories):,}, 음수 "
        f"{sum(c.survival.dropped_negative for c in official.categories):,}"
    )
    print(
        f"업종 수(H에 있는 업태) {len(data.categories)}, 상위 칩 "
        f"{[c.name for c in data.categories if c.featured]}"
    )
    print(
        f"각주 대상(최근 10년 개업 1% 미만, 기준 {data.count_basis.recent_from if data.count_basis else '-'}): "
        f"{[c.name for c in data.categories if c.rare_recent]}"
    )
    sums_ok = all(
        c.open_now is not None and sum(c.open_now.by_region.values()) == c.open_now.seoul
        for c in data.categories
    )
    print(f"모든 업종에서 구 영업 중 합 = 서울: {sums_ok}")

    print("\n## 업종별 값 (공식, 응답 순서 — 칩 순서이고 폐업률 순이 아니다)\n")
    print(
        "| 업종 | 칩 | 서울 영업 중 | 3년 내 폐업률 | Wilson 95% | 개업연도 | 절반이 닫기까지 | 95% 구간 | 생존 개업연도 | 상태 |"
    )
    print("|---|---|---|---|---|---|---|---|---|---|")
    for c in data.categories:
        r, s = c.closure_rate, c.survival
        assert r is not None and s is not None and c.open_now is not None
        ci = "-" if r.ci is None else f"{pct(r.ci[0])}~{pct(r.ci[1])}"
        years = "-" if r.opened_year_min is None else f"{r.opened_year_min}~{r.opened_year_max}"
        syears = "-" if s.opened_year_min is None else f"{s.opened_year_min}~{s.opened_year_max}"
        sci = (
            "-"
            if s.ci_days is None
            else f"{ym(s.ci_days[0]) if s.ci_days[0] is not None else '구할 수 없음'}~{ym(s.ci_days[1]) if s.ci_days[1] is not None else '구할 수 없음'}"
        )
        chip = "상위" if c.featured else "더 보기"
        note = []
        if c.is_other:
            note.append("기타")
        if c.rare_recent:
            note.append("각주")
        print(
            f"| {c.name} | {chip} | {c.open_now.seoul:,} | {pct(r.rate)} (n {r.n:,}) | {ci} | {years} | "
            f"{ym(s.median_days)} | {sci} | {syears} | {r.status}/{s.status}{' ' + ','.join(note) if note else ''} |"
        )

    print("\n## 짧은 기록 민감도 S2 — 사후 민감도 분석, 공식 수치 아님\n")
    print("| 업종 | 폐업률 공식 | 폐업률 S2 | 생존 공식 | 생존 S2 |")
    print("|---|---|---|---|---|")
    for c in data.categories:
        if c.closure_rate is None or c.closure_rate.status == "excluded_from_base_rate":
            continue
        print(
            f"| {c.name} | {rate_cell(official, c.name)} | {rate_cell(s2, c.name)} | "
            f"{survival_cell(official, c.name)} | {survival_cell(s2, c.name)} |"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
