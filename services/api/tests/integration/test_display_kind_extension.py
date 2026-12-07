"""확장 시험: 등록표에 종류 하나를 더하는 것만으로(코드 수정 없이) 적재·정규화·층 연대기 표시까지
되고 식품 3종 값은 그대로다 (T-111 수용 기준, ADR-033 "전 업종 확장은 닫지 않는다").

더하는 종류 `virtual_shop`(가상예시상점업)·그룹 `virtual_group`·데이터셋 번호·파일 행은 모두 **가상
예시**다. 파일 형식이 식품 3종과 다른 종류(면적 컬럼 이름이 다르고 업태 컬럼이 없다)라 등록표의
종류별 형식(`columns`·`absent_columns`)도 함께 시험한다.

프로세스 등록표(`kinds.registry()`)를 이 등록표로 바꿔 둔다 — 저장소 등록표 파일에 같은 줄을 더한
것과 같다. 잡과 API는 고치지 않는다.
"""

import asyncio
import csv
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from alembic import command
from app.core.ratelimit import lookup_limiter
from app.location import kinds as kinds_module
from app.location.kinds import REGISTRY_PATH, Registry, load_registry, parse_registry, registry
from app.location.places import queries
from app.main import app
from tests.integration.conftest import _temp_database, alembic_config
from tests.integration.display_pipeline import (
    PipelineResult,
    food3_files,
    legal_dong_rows,
    passing_copy,
    rows,
    run_pipeline,
)

# 등록표에 더하는 줄 (가상 예시) — docs/runbooks/add-license-kind.md 3단계의 꼴
EXTRA = """
[[group]]
code = "virtual_group"
name = "가상 예시 묶음"
shape = "star"

[[kind]]
code = "virtual_shop"
name = "가상예시상점업"
dataset = "99999999"
group = "virtual_group"
active = true
columns = { "소재지면적" = "가상영업면적" }
absent_columns = ["업태구분명"]
"""
HEADER = [
    "개방자치단체코드",
    "관리번호",
    "인허가일자",
    "영업상태명",
    "폐업일자",
    "가상영업면적",
    "사업장명",
    "지번주소",
    "도로명주소",
    "좌표정보(X)",
    "좌표정보(Y)",
    "데이터갱신시점",
    "전화번호",
]
# 식품 골든 표본의 첫 기록(광진구 화양동 1-1 1층 101호)과 같은 층에 가상 예시 상점 두 곳
SHARED = "서울특별시 광진구 화양동 1-1 가상상가 1층"
VIRTUAL_ROWS = [
    ["3040000", "가상예시-0001", "2015-03-02", "폐업", "2018-04-30", "20.5", "가상 예시 상점 1"],
    ["3040000", "가상예시-0002", "2019-05-01", "영업/정상", "", "21.0", "가상 예시 상점 2"],
]


def virtual_file(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="cp949", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(HEADER)
        for number, row in enumerate(VIRTUAL_ROWS, start=1):
            writer.writerow(
                [*row, f"{SHARED} 10{number}호", "", "", "", "2026-12-02 22:00:00", "가상 전화"]
            )
    return path


def run(url: str, kinds: Registry, files: list[tuple[str, Path]], dongs: Any) -> PipelineResult:
    async def work() -> PipelineResult:
        engine = create_async_engine(url, poolclass=NullPool)
        try:
            return await run_pipeline(engine, kinds, files, dongs)
        finally:
            await engine.dispose()

    return asyncio.run(work())


def query(url: str, sql: str) -> list[tuple[Any, ...]]:
    async def work() -> list[tuple[Any, ...]]:
        engine = create_async_engine(url, poolclass=NullPool)
        try:
            return await rows(engine, sql)
        finally:
            await engine.dispose()

    return asyncio.run(work())


@pytest.fixture
def extended(monkeypatch: pytest.MonkeyPatch) -> Iterator[Registry]:
    """프로세스 등록표 = 저장소 등록표 + `EXTRA` (파일에 줄을 더한 것과 같다)."""
    current = parse_registry(REGISTRY_PATH.read_text(encoding="utf-8") + EXTRA)
    kinds_module.registry.cache_clear()
    monkeypatch.setattr(kinds_module, "load_registry", lambda path=REGISTRY_PATH: current)
    yield current
    kinds_module.registry.cache_clear()


@pytest.fixture
def runs(extended: Registry, tmp_path: Path) -> Iterator[dict[str, Any]]:
    assert registry() is extended
    food = [(code, passing_copy(path, tmp_path / "food3")) for code, path in food3_files()]
    shop = [
        ("virtual_shop", virtual_file(tmp_path / "shop" / "가상_가상예시상점업_서울특별시.csv"))
    ]
    dongs = legal_dong_rows(path for _, path in food + shop)
    for alone_url in _temp_database():
        command.upgrade(alembic_config(alone_url), "head")
        # 식품 3종만, 저장소 등록표 그대로
        alone = run(alone_url, load_registry(REGISTRY_PATH), food, dongs)
        for both_url in _temp_database():
            command.upgrade(alembic_config(both_url), "head")
            together = run(both_url, registry(), food + shop, dongs)
            yield {"alone": (alone_url, alone), "together": (both_url, together)}


STATS = {
    "records": """SELECT license_type, mgmt_no, status, opened_on, closed_on, pnu, floor,
                         bulk_closure, stale_suspect, stale_area_match
                  FROM license_record WHERE license_type <> 'virtual_shop' ORDER BY 1, 2""",
    "priors": """SELECT r.mgmt_no, p.prior_closures_floor, p.prior_closures_floor_ex_surge,
                        p.max_concurrent_at_open
                 FROM record_prior p JOIN license_record r ON r.id = p.record_id ORDER BY 1""",
    "surge": "SELECT * FROM closure_surge_day ORDER BY 1, 2, 3",
    "rates": "SELECT scope_code, floor_scale, prior_bucket, n, events, rate FROM base_rate "
    "ORDER BY 1, 2, 3",
}


def test_registry_line_alone_makes_the_kind_visible(
    runs: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    url = runs["together"][0]
    loaded = query(
        url,
        "SELECT mgmt_no, area_m2, biz_category, floor FROM license_record "
        "WHERE license_type = 'virtual_shop' ORDER BY 1",
    )
    # 종류별 형식: 면적은 등록표가 적은 컬럼에서, 업태는 없으니 비어 있다
    assert [(m, str(a), c, f) for m, a, c, f in loaded] == [
        ("가상예시-0001", "20.50", None, "1"),
        ("가상예시-0002", "21.00", None, "1"),
    ]
    pnu = query(url, "SELECT pnu FROM license_record WHERE mgmt_no = '가상예시-0001'")[0][0]

    engine: AsyncEngine = create_async_engine(url, poolclass=NullPool)
    monkeypatch.setattr(queries, "get_engine", lambda: engine)
    lookup_limiter.reset()
    with TestClient(app) as client:
        response = client.get(f"/api/v1/places/{pnu}/floors/1")
    lookup_limiter.reset()
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    kinds_in_history = {record["license_type"] for record in data["history"]}
    assert "virtual_shop" in kinds_in_history and kinds_in_history - {"virtual_shop"}
    assert {
        "code": "virtual_shop",
        "name": "가상예시상점업",
        "label": "가상예시상점업",
        "group": {"code": "virtual_group", "name": "가상 예시 묶음", "shape": "star"},
    } in data["license_kinds"]
    # 기준율 카드의 기준 업종은 그대로 식품 3종이다 (T-111 — 화면이 카드를 숨길지 정하는 값)
    assert [kind["code"] for kind in data["base_rate_kinds"]] == [
        "general_restaurant",
        "rest_restaurant",
        "bakery",
    ]


def test_food3_values_stay_the_same(runs: dict[str, Any]) -> None:
    for name, sql in STATS.items():
        assert query(runs["together"][0], sql) == query(runs["alone"][0], sql), name
    alone: PipelineResult = runs["alone"][1]
    together: PipelineResult = runs["together"][1]
    assert together.stats.computation.card == alone.stats.computation.card
    assert together.stats.computation.rates == alone.stats.computation.rates
