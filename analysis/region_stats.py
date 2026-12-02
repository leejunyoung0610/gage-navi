"""구별 지표 보고서 (T-124, docs/10 §7.5) — 공식 값과 짧은 기록 민감도(사후, 공식 수치 아님).

공식 값은 `jobs.compute_base_rates`가 저장한 모형 카드 `by_region`과 `/stats/regions`의 셈 SQL이다.
이 스크립트는 그 값을 읽어 표로 옮기고, 짧은 기록(`status='closed'`이고 `closed_on − opened_on ≤ 30일`)을
뺀 민감도(S1·S2, T-126과 같은 방식)를 계산한다. 30일은 T-126에서 결과를 본 뒤 고른 값이다.

- S1: 과거 폐업 횟수에서 짧은 기록의 폐업을 세지 않는다. 구별 지표는 과거 폐업 버킷을 쓰지 않으므로
  정의상 공식 값과 같다 — 같은지 확인만 한다
- S2: 코호트에서 짧은 기록을 뺀다. 층 규모·뺄 규모(`holds`)는 공식 계산 그대로다(T-126과 같다)

자체 검사: 같은 함수로 다시 센 공식 값이 모형 카드 `by_region`과 같아야 한다. 다르면 종료 코드 1.
집계만 출력한다(상호·주소·관리번호 없음).

실행 (저장소 루트에서):
    cd services/api && PYTHONPATH=. uv run --env-file ../../.env \\
        python ../../analysis/region_stats.py > ../../analysis/region_stats.out.txt
"""

import asyncio
import os
import sys
from decimal import Decimal

import pandas as pd
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.location.history.build import statistical
from app.location.places.queries import PlaceReader
from app.location.stats.base_rate import MIN_DISPLAY_N, Setting, build_cohort, cohort_to
from app.location.stats.card import ModelCardPayload
from app.location.stats.floor_scale import scale_at_open
from app.location.stats.job import _COLUMNS, _RECORDS, default_as_of
from app.location.stats.region import RegionRatesOut, previous_month, region_rates
from app.location.stats.regions_router import _COUNTS, _LATEST_CARD, _REGION_NAMES

SHORT_DAYS = 30  # T-126에서 결과를 본 뒤 고른 값
BAND_LABELS = {"lower": "서울보다 낮음", "similar": "비슷함", "higher": "서울보다 높음", None: "-"}


def pct(value: Decimal | None) -> str:
    return "-" if value is None else f"{float(value) * 100:.2f}%"


def ci(rate: RegionRatesOut, code: str) -> str:
    row = next(r for r in rate.sigungu if r.code == code)
    return "-" if row.ci is None else f"{pct(row.ci[0])}~{pct(row.ci[1])}"


def short_flags(records: pd.DataFrame) -> "pd.Series[bool]":
    opened = pd.to_datetime(records["opened_on"], errors="coerce")
    closed = pd.to_datetime(records["closed_on"], errors="coerce")
    tenure = (closed - opened).dt.days
    return ((records["status"] == "closed") & (tenure <= SHORT_DAYS)).fillna(False).astype(bool)


async def load() -> tuple[pd.DataFrame, object, ModelCardPayload, list[tuple[str, str]], list]:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as conn:
            as_of = await default_as_of(conn)
            records = pd.DataFrame(
                (await conn.execute(text(_RECORDS))).all(), columns=list(_COLUMNS)
            )
            card_row = (await conn.execute(text(_LATEST_CARD))).one()
            names = [(str(c), str(n)) for c, n in await conn.execute(text(_REGION_NAMES))]
            data_as_of = await PlaceReader(conn).as_of()
            assert data_as_of is not None
            first, last = previous_month(data_as_of)
            counts = (await conn.execute(text(_COUNTS), {"first": first, "last": last})).all()
    finally:
        await engine.dispose()
    card = ModelCardPayload.model_validate(card_row[1])
    return records, (as_of, data_as_of, first), card, names, counts


def main() -> int:
    records, dates, card, names, counts = asyncio.run(load())
    as_of, data_as_of, month_first = dates  # type: ignore[misc]
    official = card.by_region
    if official is None or card.by_floor_scale is None:
        print("모형 카드에 by_region이 없어요. jobs.compute_base_rates를 먼저 실행하세요.")
        return 1
    codes = [code for code, _ in names]
    holds = {name: scale.holds for name, scale in card.by_floor_scale}
    cohort = build_cohort(records, Setting(), cohort_to(as_of))
    scale = scale_at_open(records, as_of)

    again = region_rates(cohort, scale, holds, codes)
    if again != official:
        print("자체 검사 실패: 다시 센 공식 값이 모형 카드 by_region과 달라요", file=sys.stderr)
        return 1
    print("자체 검사 통과: 같은 함수로 다시 센 공식 값 = 모형 카드 `by_region`")

    floor_records = statistical(records[records["pnu"].notna()])
    short = short_flags(floor_records)
    # S1: 과거 폐업 횟수만 바뀐다 → 구별 비율(버킷 없음)은 코호트·사건이 같아 그대로다
    s1 = region_rates(cohort, scale, holds, codes)
    print(f"S1 = 공식 값: {s1 == official}")
    s2_cohort = cohort[~short.reindex(cohort.index, fill_value=False)]
    s2 = region_rates(s2_cohort, scale, holds, codes)

    print(f"\n기준일 {as_of}, 모형 카드 {card.data.snapshot_label}, 코호트 {card.data.n:,}건")
    print(f"뺀 층 규모(holds = false): {official.excluded_floor_scales}")
    print(f"구별 지표 코호트(서울): 공식 {official.seoul.n:,}건, S2 {s2.seoul.n:,}건")
    print(f"서울 p̂: 공식 {pct(official.seoul.rate)}, S2 {pct(s2.seoul.rate)}")
    print(
        f"서울 Wilson 95%: 공식 {pct(official.seoul.ci[0])}~{pct(official.seoul.ci[1])}"  # type: ignore[index]
    )
    print(f"구 n 합 = 서울 n: {sum(r.n for r in official.sigungu) == official.seoul.n}")
    print(f"n < {MIN_DISPLAY_N} 구: {sum(1 for r in official.sigungu if r.n < MIN_DISPLAY_N)}곳")

    print("\n## 구별 3년 내 폐업률 (공식 / S2)\n")
    print("| 구 | n | 3년 내 폐업률 | Wilson 95% | 색 구간 | S2 n | S2 폐업률 | 차이 | S2 색 구간 |")
    print("|---|---|---|---|---|---|---|---|---|")
    name_of = dict(names)
    for row, row2 in zip(official.sigungu, s2.sigungu, strict=True):
        diff = (
            "-"
            if row.rate is None or row2.rate is None
            else f"{(float(row2.rate) - float(row.rate)) * 100:+.2f}%p"
        )
        print(
            f"| {name_of[row.code]} ({row.code}) | {row.n:,} | {pct(row.rate)} | "
            f"{ci(official, row.code)} | {BAND_LABELS[row.band]} | {row2.n:,} | "
            f"{pct(row2.rate)} | {diff} | {BAND_LABELS[row2.band]} |"
        )
    tally: dict[str, int] = {}
    for row in official.sigungu:
        tally[BAND_LABELS[row.band]] = tally.get(BAND_LABELS[row.band], 0) + 1
    changed = sum(1 for a, b in zip(official.sigungu, s2.sigungu, strict=True) if a.band != b.band)
    print(f"\n색 구간 수(공식): {tally}. S2에서 색 구간이 바뀐 구: {changed}곳")

    print(f"\n## 셈 3개 (데이터 기준일 {data_as_of}, 한 달 창 {month_first:%Y-%m})\n")
    print("| 구 | 기록 수 | 지금 영업 중 | 개업 | 폐업 | 급증일 폐업(뺌) |")
    print("|---|---|---|---|---|---|")
    by_code = {str(r[0]): [int(v) for v in r[1:]] for r in counts}
    for code, name in names:
        values = by_code.get(code, [0, 0, 0, 0, 0])
        print(f"| {name} ({code}) | " + " | ".join(f"{v:,}" for v in values) + " |")
    seoul = [sum(v[i] for v in by_code.values()) for i in range(5)]
    in_list = [sum(by_code.get(c, [0] * 5)[i] for c in codes) for i in range(5)]
    print("| 서울 | " + " | ".join(f"{v:,}" for v in seoul) + " |")
    outside = sorted(set(by_code) - set(codes))
    print(f"\n구 목록 밖 PNU 앞 5자리: {outside} → 구 합 = 서울: {in_list == seoul}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
