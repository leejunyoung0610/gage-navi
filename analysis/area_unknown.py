"""면적 미상 그룹 조사 (T-109, 2026-12-02) — docs/10 §7.3 "면적 미상 그룹" 결정의 근거.

집계만 출력한다. 상호·주소·원문 값은 출력하지 않는다. 원본 데이터는 저장소에 없다.
파이프라인(jobs.normalize → jobs.build_history)이 채운 로컬 DB를 읽고, 기준율 코호트는
통계 잡과 같은 쿼리·`build_cohort`(기본 설정)로 만든다. 원본 `소재지면적`은 각 기록의 마지막
스냅샷 `license_raw.payload`에서 읽는다.

실행 (저장소 루트에서):
    cd services/api && PYTHONPATH=. uv run --env-file ../../.env \
        python ../../analysis/area_unknown.py > ../../analysis/area_unknown.out.txt
"""

import asyncio
import os
from decimal import Decimal, InvalidOperation

import pandas as pd
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.location.stats.base_rate import Setting, build_cohort, cohort_to, surge_flags
from app.location.stats.card import area_band
from app.location.stats.job import _COLUMNS, _RECORDS, default_as_of

RAW = """
SELECT r.id, raw.payload ? '소재지면적' AS has_key, raw.payload ->> '소재지면적' AS area_raw
FROM license_record r
LEFT JOIN license_raw raw
  ON raw.snapshot_id = r.last_snapshot_id AND raw.license_type = r.license_type
 AND raw.mgmt_no = r.mgmt_no
"""


def raw_kind(has_key: object, value: object) -> str:
    if has_key is None:
        return "원본 행 없음"
    if not has_key:
        return "열 없음"
    if value is None:
        return "null"
    text_value = str(value).strip()
    if text_value == "":
        return "빈 문자열"
    try:
        number = Decimal(text_value.replace(",", ""))
    except InvalidOperation:
        return "숫자 아닌 글자"
    if not number.is_finite():
        return "숫자 아닌 글자"
    if number == 0:
        return "0"
    if number < 0:
        return "음수"
    if number > Decimal("99999999.99"):
        return "범위 초과"
    return "양수"


def pct(part: float, whole: float) -> str:
    return "-" if whole == 0 else f"{part / whole * 100:.2f}%"


async def main() -> None:
    engine = create_async_engine(os.environ["DATABASE_URL"])
    async with engine.connect() as conn:
        as_of = await default_as_of(conn)
        records = pd.DataFrame((await conn.execute(text(_RECORDS))).all(), columns=list(_COLUMNS))
        raw = pd.DataFrame((await conn.execute(text(RAW))).all(), columns=["id", "has_key", "v"])
    await engine.dispose()

    last = cohort_to(as_of)
    cohort = build_cohort(records, Setting(), last)
    raw = raw.set_index("id")
    cohort = cohort.assign(
        unknown=area_band(cohort["area_m2"]) == "unknown",
        kind=[raw_kind(raw.at[i, "has_key"], raw.at[i, "v"]) for i in cohort["id"]],
    )
    unk, known = cohort[cohort["unknown"]], cohort[~cohort["unknown"]]
    print(f"기준일 {as_of}, 코호트 {len(cohort):,}건")
    print(f"면적 미상 {len(unk):,}건, 면적 있음 {len(known):,}건")

    print("\n## 1. 원본 소재지면적 종류 × 정규화 area_m2 (코호트)")
    stored = pd.Series("양수", index=cohort.index)
    stored[cohort["area_m2"].isna()] = "NULL"
    stored[cohort["area_m2"] == 0] = "0"
    table = pd.crosstab(cohort["kind"].rename("원본"), stored.rename("저장"))
    print(table.to_string())
    print("\n면적 미상 안에서 원본 종류별 n / 3년 내 폐업률")
    for kind, rows in unk.groupby("kind"):
        print(f"  {kind}: {len(rows):,}건, 폐업률 {pct(rows['event'].sum(), len(rows))}")

    print("\n## 2. 폐업 처리 몰린 날")
    print("기본 설정 코호트는 급증일(bulk_closure) 폐업 기록을 이미 뺐다 → 코호트 안에서는 0%")
    wide = build_cohort(records, Setting(), last, keep_surge=True)
    wide = wide.assign(unknown=area_band(wide["area_m2"]) == "unknown")
    w0_days = surge_flags(records, "w0_citywide_100")
    for label, rows in (("급증일 기록을 남긴 코호트", wide),):
        for name, part in (
            (" 면적 미상", rows[rows["unknown"]]),
            (" 면적 있음", rows[~rows["unknown"]]),
        ):
            surge = part["surge"].sum()
            share = pct(surge, len(part))
            print(f"{label}{name}: {len(part):,}건 중 급증일 폐업 {surge:,}건 ({share})")
    for name, part in (("면적 미상", unk), ("면적 있음", known)):
        hit = w0_days[part.index].sum()
        print(
            f"코호트 {name}: 서울 전체 일반음식점 폐업 하루 100건 이상인 날(W0 정의) 폐업 "
            f"{hit:,}건 ({pct(hit, len(part))})"
        )
    print("\n## 3. 개업연도별 면적 미상 비율과 미상 그룹 분포")
    year = cohort["opened_on"].dt.year
    by_year = cohort.groupby(year).agg(n=("id", "size"), unknown=("unknown", "sum"))
    by_year["미상 비율"] = [
        pct(u, n) for u, n in zip(by_year["unknown"], by_year["n"], strict=True)
    ]
    by_year["미상 중 비중"] = [pct(u, len(unk)) for u in by_year["unknown"]]
    print(by_year.to_string())

    print("\n## 4. 영업 기간 (그룹 전체 중 개업 후 며칠 안에 폐업한 비율)")
    for name, part in (("면적 미상", unk), ("면적 있음", known)):
        tenure = part["tenure_days"]
        print(
            f"{name}: 30일 이내 {pct((tenure <= 30).sum(), len(part))}, "
            f"180일 이내 {pct((tenure <= 180).sum(), len(part))}, "
            f"폐업일이 개업일과 같거나 앞섬 {pct((tenure <= 0).sum(), len(part))}, "
            f"폐업 기록의 영업 기간 중앙값 {tenure.median():.0f}일"
        )

    print("\n## 5. 인허가 종류")
    for name, part in (("면적 미상", unk), ("면적 있음", known)):
        counts = part["license_type"].value_counts()
        cells = ", ".join(f"{k} {v:,}건 ({pct(v, len(part))})" for k, v in counts.items())
        print(f"{name}: {cells}")
    for kind, rows in unk.groupby("license_type"):
        print(f"  미상 {kind}: 폐업률 {pct(rows['event'].sum(), len(rows))}")


asyncio.run(main())
