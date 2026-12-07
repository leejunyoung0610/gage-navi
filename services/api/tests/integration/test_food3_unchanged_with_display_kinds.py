"""식품 3종 + 표시 전용 4종을 함께 적재해도 식품 3종 통계·판정·급증일이 그대로다 (T-111 수용 기준).

같은 식품 3종 파일로 두 DB를 만든다 — A: 식품 3종만, B: 식품 3종 + 미용업·이용업·노래연습장업·PC방.
B의 식품 3종 값(`license_record` 모든 열, `bulk_closure`, `closure_surge_day`의 식품 3종 셈 묶음,
`record_prior`, 층 규모, `base_rate`, 모형 카드)이 A와 같아야 한다(docs/10 §7.0, ADR-033 개정).

- 식품 3종: 골든 표본(가상 예시). 마포구 2020-03-09에 식품 3종을 합쳐야만 생기는 급증일(30건)이 있다
- 미용업: T-131 픽스처(실제 행) + **가상 예시 행** — 같은 관할·같은 날(마포구 2020-03-09)에 미용업
  폐업 30건과 평소 하루 1건(5일)을 더했다. 그날은 두 셈 묶음에서 함께 급증일이 되고(같은 관할·날짜가
  두 행), 합쳐 세면 식품 3종의 평소 건수가 바뀐다 — 셈 묶음별로 세는 것을 시험한다
- 노래연습장업은 저장소 등록표에서 닫혀 있다(데이터셋 번호 확인 전). 시험용 등록표만 가상 예시
  번호로 연다(`display_pipeline.registry_text`)
"""

import asyncio
import csv
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from alembic import command
from app.location.kinds import DISPLAY_ONLY, FOOD3, Registry
from tests.integration.conftest import _temp_database, alembic_config
from tests.integration.display_pipeline import (
    PipelineResult,
    food3_files,
    kind_file,
    legal_dong_rows,
    make_registry,
    passing_copy,
    rows,
    run_pipeline,
)

DISPLAY_KINDS = ("beauty", "barber", "karaoke", "pc_room")
MAPO = "3130000"  # 골든 표본의 마포구 관할 코드 (가상 예시 표본과 같은 값)
SURGE_DAY = "2020-03-09"


def beauty_with_surge(source: Path, directory: Path) -> Path:
    """미용업 픽스처 + 가상 예시 행: 마포구 평소 하루 1건(5일) + 2020-03-09 30건 폐업."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / source.name
    with source.open(encoding="cp949", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader)
        lines = list(reader)
    template = dict(zip(header, lines[0], strict=True))
    extra = []
    days = [f"2020-02-0{day}" for day in range(1, 6)] + [SURGE_DAY] * 30
    for number, day in enumerate(days, start=1):
        row = dict.fromkeys(header, "")
        row |= {
            "개방자치단체코드": MAPO,
            "관리번호": f"{MAPO}-가상예시-{number:04d}",
            "인허가일자": "2015-01-02",
            "영업상태명": "폐업",
            "폐업일자": day,
            "사업장명": f"가상 예시 미용실 {number}",
            "업태구분명": "일반미용업",
            "지번주소": f"서울특별시 마포구 서교동 {number} 가상빌딩 2층",
            "데이터갱신시점": template["데이터갱신시점"],
        }
        extra.append([row[column] for column in header])
    with path.open("w", encoding="cp949", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows([*lines, *extra])
    return path


def run(
    url: str, kinds: Registry, files: list[tuple[str, Path]], dongs: list[tuple[str, str, str, str]]
) -> PipelineResult:
    async def work() -> PipelineResult:
        engine = create_async_engine(url, poolclass=NullPool)
        try:
            return await run_pipeline(engine, kinds, files, dongs)
        finally:
            await engine.dispose()

    return asyncio.run(work())


def query(url: str, sql: str) -> list[tuple[Any, ...]]:
    async def work() -> list[tuple[Any, ...]]:
        engine: AsyncEngine = create_async_engine(url, poolclass=NullPool)
        try:
            return await rows(engine, sql)
        finally:
            await engine.dispose()

    return asyncio.run(work())


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    kinds = make_registry(activate=["karaoke"])
    work = tmp_path_factory.mktemp("t111")
    food = [(code, passing_copy(path, work / "food3")) for code, path in food3_files()]
    beauty = beauty_with_surge(passing_copy(kind_file("beauty"), work / "source"), work / "beauty")
    display = [("beauty", beauty)] + [
        (code, passing_copy(kind_file(code), work / "kinds")) for code in DISPLAY_KINDS[1:]
    ]
    # 두 DB에 같은 법정동 표(두 실행의 모든 파일 주소)를 넣는다
    dongs = legal_dong_rows(path for _, path in food + display)
    for food_url in _temp_database():
        command.upgrade(alembic_config(food_url), "head")
        alone = run(food_url, kinds, food, dongs)
        for both_url in _temp_database():
            command.upgrade(alembic_config(both_url), "head")
            together = run(both_url, kinds, food + display, dongs)
            yield {"alone": (food_url, alone), "together": (both_url, together)}


FOOD_RECORDS = """
SELECT license_type, mgmt_no, jurisdiction_code, name, biz_category, status, status_raw,
       opened_on, closed_on, area_m2, jibun_addr, road_addr, pnu, sigungu_code, floor, floor_source,
       ho_list, ST_AsText(geom), bulk_closure, stale_suspect, stale_area_match, no_fixed_place,
       source_updated_at, last_snapshot_id, parse_version
FROM license_record WHERE license_type IN ('general_restaurant', 'rest_restaurant', 'bakery')
ORDER BY license_type, mgmt_no
"""
PRIORS = """
SELECT r.license_type, r.mgmt_no, p.prior_closures_floor, p.prior_closures_floor_ex_surge,
       p.max_concurrent_at_open, p.method_version
FROM record_prior p JOIN license_record r ON r.id = p.record_id ORDER BY 1, 2
"""
SURGE = """
SELECT count_group, jurisdiction_code, closed_on, jurisdiction_label, closure_count, median_daily
FROM closure_surge_day ORDER BY 1, 2, 3
"""
# 식품 3종 기록이 있는 층의 층 규모 (화면 기준율 카드가 쓰는 값 — 통계, docs/10 §7.0)
FOOD_FLOOR_SCALES = """
SELECT f.pnu, f.floor, f.max_concurrent FROM floor_summary f
WHERE EXISTS (SELECT 1 FROM license_record r WHERE r.pnu = f.pnu AND r.floor = f.floor
              AND r.license_type IN ('general_restaurant', 'rest_restaurant', 'bakery'))
ORDER BY 1, 2
"""
RATES = """
SELECT snapshot_label, method_version, scope_code, license_group, floor_scale, prior_bucket, n,
       events, rate, ci_low, ci_high, cohort_from, cohort_to
FROM base_rate ORDER BY scope_code, floor_scale, prior_bucket
"""


def both(runs: dict[str, Any], sql: str) -> tuple[list[tuple[Any, ...]], list[tuple[Any, ...]]]:
    return query(runs["alone"][0], sql), query(runs["together"][0], sql)


def test_display_kinds_are_loaded(runs: dict[str, Any]) -> None:
    """B에는 4종 기록이 실제로 들어갔다(시험이 비어 있지 않다)."""
    sql = "SELECT license_type, count(*) FROM license_record GROUP BY 1"
    together = dict(query(runs["together"][0], sql))
    alone = dict(query(runs["alone"][0], sql))
    assert all(together.get(code, 0) > 0 for code in DISPLAY_KINDS)
    assert not set(alone) & set(DISPLAY_KINDS)


def test_food3_records_are_unchanged(runs: dict[str, Any]) -> None:
    alone, together = both(runs, FOOD_RECORDS)
    assert len(alone) > 0
    assert together == alone


def test_food3_surge_days_are_unchanged_and_display_kinds_count_apart(
    runs: dict[str, Any],
) -> None:
    alone, together = both(runs, SURGE)
    assert [row for row in together if row[0] == FOOD3] == alone
    assert all(row[0] == FOOD3 for row in alone)
    # 같은 관할·같은 날이 두 셈 묶음에서 함께 급증일이다 (건수는 그 묶음의 종류만)
    surge_day = [row for row in together if row[1] == MAPO and str(row[2]) == SURGE_DAY]
    assert [(row[0], row[4]) for row in surge_day] == [(DISPLAY_ONLY, 30), (FOOD3, 30)]


def test_food3_priors_and_floor_scales_are_unchanged(runs: dict[str, Any]) -> None:
    alone, together = both(runs, PRIORS)
    assert len(alone) > 0
    assert together == alone  # 표시 전용 종류의 기록은 record_prior에 행이 없다
    alone_scales, together_scales = both(runs, FOOD_FLOOR_SCALES)
    assert together_scales == alone_scales


def test_base_rates_and_model_card_are_unchanged(runs: dict[str, Any]) -> None:
    alone_rates, together_rates = both(runs, RATES)
    assert together_rates == alone_rates
    alone: PipelineResult = runs["alone"][1]
    together: PipelineResult = runs["together"][1]
    # 저장 여부와 상관없이 계산 결과(모형 카드 전체·기준율 행)가 같다. 바탕 스냅샷은 식품 3종뿐이다
    assert together.stats.computation.card == alone.stats.computation.card
    assert together.stats.computation.rates == alone.stats.computation.rates
    assert together.stats.saved == alone.stats.saved
    assert together.stats.computation.card.data.snapshot_ids == [1, 2, 3]
    assert alone.stats.computation.card.data.n > 0  # 코호트가 비어 있지 않다(비교가 의미 있다)
    assert len(alone_rates) == (len(alone.stats.computation.rates) if alone.stats.saved else 0)


def test_jurisdiction_key_kinds_pass_dv2(runs: dict[str, Any]) -> None:
    """노래연습장업·PC방: 원문 관리번호가 관할마다 겹치지만 내부 키 `{관할}-{관리번호}`로 적재되고
    DV2를 통과한다(docs/03 D1.1, 2026-12-06 사용자 결정)."""
    url = runs["together"][0]
    checks = dict(
        query(
            url,
            "SELECT license_type, validation->'normalize'->'checks'->'DV2' FROM data_snapshot "
            "WHERE license_type IN ('karaoke', 'pc_room')",
        )
    )
    assert checks == {kind: {"result": "pass", "duplicates": 0} for kind in ("karaoke", "pc_room")}
    repeated = query(
        url,
        "SELECT license_type, count(*) FROM (SELECT license_type, payload->>'관리번호' AS number "
        "FROM license_raw WHERE license_type IN ('karaoke', 'pc_room') GROUP BY 1, 2 "
        "HAVING count(*) > 1) repeated GROUP BY 1 ORDER BY 1",
    )
    assert [kind for kind, count in repeated if count > 0] == ["karaoke", "pc_room"]
    keys = query(
        url,
        "SELECT count(*), count(*) FILTER (WHERE mgmt_no LIKE jurisdiction_code || '-%') "
        "FROM license_record WHERE license_type IN ('karaoke', 'pc_room')",
    )
    assert keys[0][0] > 0 and keys[0][0] == keys[0][1]  # 모두 관할 코드로 시작한다
