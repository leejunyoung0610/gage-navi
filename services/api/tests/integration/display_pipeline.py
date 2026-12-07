"""통합 시험용 파이프라인: 원천 파일 → 적재·정규화·미갱신 표시·층 이력·기준율 (T-111).

식품 3종은 골든 표본(`tests/golden/data/food3`, 업소·주소·관리번호 모두 가상 예시), 표시 전용 종류는
T-131 픽스처(`tests/unit/data/license_files`, 실제 행에서 전화번호를 지운 것)를 쓴다.
법정동코드는 파일 주소에서 읽은 법정동 이름에 붙인 **가상 예시 코드**(`99…`)다.

운영처럼 잡을 차례대로 부르고, 등록표는 인자(`kinds`)로 넘긴다 — 시험용 등록표가 저장소 등록표와
다른 곳은 "가상 예시" 값뿐이다(노래연습장업 데이터셋 번호 등).

두 표본은 DV 경계 사례를 일부러 담고 있어(번지 없는 지번, 형식이 틀린 날짜 — 표본이 작아 실패율이
기준을 넘는다) 그대로 적재하면 정규화가 반영되지 않는다. 그래서 적재 전에 그 행만 뺀 사본을 만든다
(`passing_copy` — 지번을 읽을 수 있고 인허가일자가 날짜인 행). 뺀 행은 골든·형식 시험이 따로 본다.
"""

import csv
import json
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.address.jurisdiction import jurisdiction_sigungu
from app.address.pnu import parse_jibun
from app.location.history.job import build_history
from app.location.ingest.license_file import ingest_file, inspect_file, iter_rows
from app.location.kinds import REGISTRY_PATH, Registry, parse_registry
from app.location.kinds_sync import sync_kinds
from app.location.normalize.job import run_normalize
from app.location.normalize.records import parse_record_date
from app.location.source_columns import JIBUN_ADDR, JURISDICTION, OPENED_ON
from app.location.stats.job import BaseRateResult, compute_base_rates
from jobs.flag_stale_suspects import flag

API_ROOT = Path(__file__).resolve().parents[2]
FOOD3_DIR = API_ROOT / "tests" / "golden" / "data" / "food3"
KIND_DIR = API_ROOT / "tests" / "unit" / "data" / "license_files"
AS_OF = date(2026, 12, 2)  # 골든 표본의 데이터갱신시점과 같은 날

# 시험용 가상 예시 데이터셋 번호 (실제 번호가 아니다)
VIRTUAL_DATASET = "99999999"


def food3_files() -> list[tuple[str, Path]]:
    """식품 3종 골든 표본 (종류 코드, 파일). 파일 이름의 원천 이름으로 종류를 찾는다."""
    names = {"일반음식점": "general_restaurant", "휴게음식점": "rest_restaurant"}
    names["제과점영업"] = "bakery"
    files = []
    for path in sorted(FOOD3_DIR.glob("*.csv")):
        source = path.name.split("_")[1]
        files.append((names[source], path))
    return files


def kind_file(code: str) -> Path:
    manifest = json.loads((KIND_DIR / "manifest.json").read_text(encoding="utf-8"))
    for entry in manifest["files"]:
        if entry["kind"] == code:
            return KIND_DIR / str(entry["file"])
    raise KeyError(code)


def registry_text(*, activate: Sequence[str] = (), extra: str = "") -> str:
    """저장소 등록표 + 시험용 변경.

    `activate`: 적재를 열 종류. 데이터셋 번호가 비어 있으면(노래연습장업 — 확인 전) 가상 예시 번호를
    넣는다. `extra`: 끝에 더할 TOML(가상 예시 종류 등).
    """
    source = REGISTRY_PATH.read_text(encoding="utf-8")
    blocks = source.split("[[kind]]")
    for index, block in enumerate(blocks):
        found = re.search(r'^code = "([a-z_]+)"', block, re.MULTILINE)
        if found is None or found.group(1) not in activate:
            continue
        block = re.sub(r'^dataset = "".*$', f'dataset = "{VIRTUAL_DATASET}"', block, flags=re.M)
        block = re.sub(r"^active = false.*$", "active = true", block, flags=re.MULTILINE)
        blocks[index] = block
    return "[[kind]]".join(blocks) + extra


def make_registry(*, activate: Sequence[str] = (), extra: str = "") -> Registry:
    return parse_registry(registry_text(activate=activate, extra=extra))


def passing_copy(path: Path, directory: Path) -> Path:
    """DV를 통과하는 행만 남긴 사본(같은 이름·인코딩·컬럼).

    남기는 행: 지번을 읽을 수 있고 인허가일자가 날짜인 행."""
    encoding = inspect_file(path).encoding
    with path.open(encoding=encoding, newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader)
        kept = []
        for values in reader:
            row = dict(zip(header, values, strict=True))
            sigungu = jurisdiction_sigungu(row.get(JURISDICTION))
            if parse_jibun(row[JIBUN_ADDR], sigungu) is None:
                continue
            if parse_record_date(row[OPENED_ON]) is None:
                continue
            kept.append(values)
    directory.mkdir(parents=True, exist_ok=True)
    copy = directory / path.name
    with copy.open("w", encoding=encoding, newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(kept)
    return copy


def legal_dong_rows(paths: Iterable[Path]) -> list[tuple[str, str, str, str]]:
    """파일 주소의 법정동 이름 → (가상 예시 코드, 시도, 시군구, 전체 이름)."""
    names: set[str] = set()
    for path in paths:
        encoding = inspect_file(path).encoding
        for row in iter_rows(path, encoding):
            parts = parse_jibun(row[JIBUN_ADDR], jurisdiction_sigungu(row.get(JURISDICTION)))
            if parts is not None:
                names.add(parts.full_name)
    rows = []
    for number, name in enumerate(sorted(names)):
        words = name.split()
        sigungu = words[1] if len(words) > 1 else ""
        rows.append((f"99{number:08d}", words[0], sigungu, name))
    return rows


@dataclass(frozen=True)
class PipelineResult:
    stats: BaseRateResult


async def run_pipeline(
    engine: AsyncEngine,
    kinds: Registry,
    files: Sequence[tuple[str, Path]],
    dongs: Sequence[tuple[str, str, str, str]],
    as_of: date = AS_OF,
) -> PipelineResult:
    """등록표 동기화 → 법정동(`dongs` — `legal_dong_rows`) → 적재(파일 순서) → 정규화 → 미갱신 표시
    → 층 이력 → 기준율. 두 DB를 견줄 때는 같은 `dongs`를 넘긴다(법정동 코드가 같아야 PNU가 같다)."""
    await sync_kinds(engine, kinds)
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO legal_dong (code, sido, sigungu, full_name) "
                "VALUES (:code, :sido, :sigungu, :full_name)"
            ),
            [
                {"code": code, "sido": sido, "sigungu": sigungu, "full_name": full_name}
                for code, sido, sigungu, full_name in dongs
            ],
        )
    for code, path in files:
        await ingest_file(engine, code, path, kinds=kinds)
    normalized = await run_normalize(engine, kinds=kinds)
    assert normalized.applied, [s.validation["failed"] for s in normalized.snapshots]
    await flag(engine, kinds=kinds)
    await build_history(engine, as_of, kinds=kinds)
    return PipelineResult(stats=await compute_base_rates(engine, as_of=as_of, kinds=kinds))


async def rows(engine: AsyncEngine, sql: str, **params: Any) -> list[tuple[Any, ...]]:
    async with engine.connect() as conn:
        return [tuple(row) for row in await conn.execute(text(sql), params)]
