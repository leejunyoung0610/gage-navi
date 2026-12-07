"""정규화 실행: `license_raw` → `license_record`·`closure_surge_day` + 검증 기록 (docs/50 §2).

종류별 최신 스냅샷을 한 번에 읽어 정규화한다. 실패 검사가 하나라도 있으면 `license_record`를
바꾸지 않고 실패한 스냅샷을 `failed`로 둔다 (기존 데이터 유지).
"""

import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

import pandas as pd
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.address.pnu import LegalDongIndex
from app.location.ingest.kind_format import FRAME_COLUMNS, KindFormatError, column_plan
from app.location.ingest.license_file import parse_source_time
from app.location.kinds import Registry, RegistryError, registry
from app.location.normalize.records import (
    PARSE_VERSION,
    RECORD_COLUMNS,
    Normalized,
    normalize,
)
from app.location.normalize.validation import Previous, build_validation


class NormalizeError(RuntimeError):
    """정규화를 시작할 수 없는 상태 (스냅샷·법정동코드 없음)."""


@dataclass(frozen=True)
class SnapshotResult:
    snapshot_id: int
    license_type: str
    status: str  # 'validated' | 'failed' | 'unchanged'(다른 스냅샷의 실패로 반영하지 않음)
    validation: dict[str, Any]


@dataclass(frozen=True)
class NormalizeResult:
    applied: bool  # license_record에 반영했다
    snapshots: tuple[SnapshotResult, ...]
    records: int
    surge_days: int
    declared_unchanged: tuple[
        str, ...
    ] = ()  # 운영자가 "이번 달 바뀌지 않았다"고 지정한 종류 (T-114)


_LATEST = """
SELECT DISTINCT ON (license_type) id, license_type, status
FROM data_snapshot
WHERE status IN ('loaded', 'validated')
ORDER BY license_type, id DESC
"""
_PREVIOUS = """
SELECT row_count, validation->'normalize'->'checks'->'DV7'->>'ratio' AS floor_ratio
FROM data_snapshot
WHERE license_type = :license_type AND status = 'validated' AND id < :id
ORDER BY id DESC LIMIT 1
"""
_STAGING = """
CREATE TEMP TABLE license_record_staging (
  license_type TEXT, mgmt_no TEXT, jurisdiction_code TEXT, name TEXT, biz_category TEXT,
  status TEXT, status_raw TEXT, opened_on DATE, closed_on DATE, area_m2 NUMERIC(10,2),
  jibun_addr TEXT, road_addr TEXT, pnu TEXT, sigungu_code TEXT, floor TEXT, floor_source TEXT,
  ho_list TEXT[], geom_ewkt TEXT, bulk_closure BOOLEAN, no_fixed_place BOOLEAN,
  source_updated_at TIMESTAMPTZ, last_snapshot_id BIGINT
) ON COMMIT DROP
"""
# `stale_suspect`는 T-017이 채운다. 여기서는 건드리지 않는다
_UPSERT = """
INSERT INTO license_record (
  license_type, mgmt_no, jurisdiction_code, name, biz_category, status, status_raw,
  opened_on, closed_on, area_m2, jibun_addr, road_addr, pnu, sigungu_code, floor, floor_source,
  ho_list, geom, bulk_closure, no_fixed_place, source_updated_at, last_snapshot_id, parse_version
)
SELECT license_type, mgmt_no, jurisdiction_code, name, biz_category, status, status_raw,
  opened_on, closed_on, area_m2, jibun_addr, road_addr, pnu, sigungu_code, floor, floor_source,
  ho_list, ST_GeomFromEWKT(geom_ewkt), bulk_closure, no_fixed_place, source_updated_at,
  last_snapshot_id, :parse_version
FROM license_record_staging
ON CONFLICT (license_type, mgmt_no) DO UPDATE SET
  jurisdiction_code = EXCLUDED.jurisdiction_code, name = EXCLUDED.name,
  biz_category = EXCLUDED.biz_category, status = EXCLUDED.status,
  status_raw = EXCLUDED.status_raw, opened_on = EXCLUDED.opened_on,
  closed_on = EXCLUDED.closed_on, area_m2 = EXCLUDED.area_m2, jibun_addr = EXCLUDED.jibun_addr,
  road_addr = EXCLUDED.road_addr, pnu = EXCLUDED.pnu, sigungu_code = EXCLUDED.sigungu_code,
  floor = EXCLUDED.floor, floor_source = EXCLUDED.floor_source, ho_list = EXCLUDED.ho_list,
  geom = EXCLUDED.geom, bulk_closure = EXCLUDED.bulk_closure,
  no_fixed_place = EXCLUDED.no_fixed_place, source_updated_at = EXCLUDED.source_updated_at,
  last_snapshot_id = EXCLUDED.last_snapshot_id, parse_version = EXCLUDED.parse_version
"""
_SURGE_INSERT = """
INSERT INTO closure_surge_day
  (count_group, jurisdiction_code, closed_on, jurisdiction_label, closure_count, median_daily,
   parse_version)
VALUES (:count_group, :jurisdiction_code, :closed_on, :jurisdiction_label, :closure_count, :median,
        :version)
"""
# 스냅샷의 원천 컬럼 이름 (적재가 파일 행을 원문 컬럼명 그대로 payload에 넣었다 — 행마다 같다)
_HEADER = """
SELECT key FROM (SELECT payload FROM license_raw WHERE snapshot_id = :id LIMIT 1) first_row,
  jsonb_object_keys(first_row.payload) AS key
"""
_SET_VALIDATION = """
UPDATE data_snapshot
SET status = :status,
    validation = validation || jsonb_build_object('normalize', CAST(:validation AS jsonb))
WHERE id = :id
"""


async def _read_snapshot(
    conn: AsyncConnection, snapshot_id: int, license_type: str, kinds: Registry
) -> pd.DataFrame:
    """스냅샷 하나의 원본 행 → 정규화 입력(`kind_format.FRAME_COLUMNS`).

    종류별 파일 형식(등록표 `columns`·`absent_columns`·`floor_columns`)으로 `payload`의 원문 컬럼을
    내부 컬럼에 맞춘다(`kind_format.column_plan` — 파일 실측과 같은 규칙, T-111). 등록표가 있다고 한
    컬럼이 원본에 없으면 멈춘다.
    """
    try:
        kind = kinds.get(license_type)
    except RegistryError as exc:
        raise NormalizeError(
            f"{exc} — 등록표를 고쳤다면 배포가 끝났는지 확인해요 (스냅샷 #{snapshot_id})."
        ) from exc
    header = [str(key) for (key,) in await conn.execute(text(_HEADER), {"id": snapshot_id})]
    if not header:
        return pd.DataFrame(columns=list(FRAME_COLUMNS))
    try:
        plan = column_plan(header, kind)
    except KindFormatError as exc:
        raise NormalizeError(f"스냅샷 #{snapshot_id}: {exc}") from exc
    columns = FRAME_COLUMNS[2:]
    selects = ", ".join(
        f"coalesce(payload->>:c{number}, '')" if plan.get(column) else "''"
        for number, column in enumerate(columns)
    )
    params: dict[str, Any] = {"id": snapshot_id}
    params |= {f"c{n}": plan[column] for n, column in enumerate(columns) if plan.get(column)}
    rows = await conn.execute(
        text(
            f"SELECT snapshot_id, license_type, {selects} FROM license_raw "
            "WHERE snapshot_id = :id ORDER BY id"
        ),
        params,
    )
    return pd.DataFrame(rows.all(), columns=list(FRAME_COLUMNS))


async def _read_raw(
    conn: AsyncConnection, snapshots: list[tuple[int, str]], kinds: Registry
) -> pd.DataFrame:
    frames = [
        await _read_snapshot(conn, snapshot_id, license_type, kinds)
        for snapshot_id, license_type in snapshots
    ]
    return pd.concat(frames, ignore_index=True)


async def _previous(conn: AsyncConnection, snapshot_id: int, license_type: str) -> Previous | None:
    row = (
        await conn.execute(text(_PREVIOUS), {"license_type": license_type, "id": snapshot_id})
    ).first()
    if row is None:
        return None
    try:
        floor_ratio = None if row.floor_ratio is None else Decimal(row.floor_ratio)
    except InvalidOperation:
        floor_ratio = None
    return Previous(row_count=int(row.row_count), floor_ratio=floor_ratio)


async def _write(conn: AsyncConnection, normalized: Normalized) -> None:
    records = normalized.records.copy()
    records["source_updated_at"] = [
        None if value is None else parse_source_time(value)
        for value in records["source_updated_at"]
    ]
    await conn.execute(text(_STAGING))
    raw_conn = await conn.get_raw_connection()
    await raw_conn.driver_connection.copy_records_to_table(  # type: ignore[union-attr]
        "license_record_staging",
        records=list(records[list(RECORD_COLUMNS)].itertuples(index=False, name=None)),
        columns=RECORD_COLUMNS,
    )
    await conn.execute(text(_UPSERT), {"parse_version": PARSE_VERSION})
    await conn.execute(text("DELETE FROM closure_surge_day"))
    # 셈 묶음마다 따로 센 급증일 (docs/10 §5) — 같은 관할·날짜가 두 묶음에 함께 있을 수 있다
    surge = [
        {
            "count_group": group,
            "jurisdiction_code": row["jurisdiction_code"],
            "closed_on": row["closed_on"],
            "jurisdiction_label": row["jurisdiction_label"],
            "closure_count": row["closure_count"],
            "median": Decimal(str(row["median"])),
            "version": PARSE_VERSION,
        }
        for group, days in sorted(normalized.surge_by_group.items())
        for row in days.to_dict("records")
    ]
    if surge:
        await conn.execute(text(_SURGE_INSERT), surge)


def check_mixed(statuses: dict[str, str], unchanged: tuple[str, ...]) -> None:
    """새로 적재된(`loaded`) 종류와 이미 반영된(`validated`) 종류가 섞이면 멈춘다 (T-114).

    섞인 채 반영하면 종류마다 다른 달이 섞이고 화면 기준일도 앞 달로 나온다. 포털이 그 종류를
    갱신하지 않아 같은 파일인 경우에만 운영자가 `unchanged`로 지정해 진행한다. 새로 적재된 종류를
    지정하거나 고른 스냅샷에 없는 종류를 지정하면 틀린 지정이라 멈춘다.
    """
    wrong = sorted(kind for kind in unchanged if statuses.get(kind) != "validated")
    if wrong:
        raise NormalizeError(
            f"--unchanged로 지정한 종류 {wrong}는 이번에 새로 적재됐거나 스냅샷이 없어요. "
            "바뀌지 않은 파일(적재가 예전 스냅샷을 돌려준 종류)만 지정하세요."
        )
    loaded = sorted(kind for kind, status in statuses.items() if status == "loaded")
    old = sorted(
        kind for kind, status in statuses.items() if status == "validated" and kind not in unchanged
    )
    if loaded and old:
        raise NormalizeError(
            f"새로 적재된 종류 {loaded}와 새 파일이 없는 종류 {old}가 섞였어요. 반영하지 않았어요. "
            f"{old}의 새 파일을 적재하거나, 포털이 그 종류를 갱신하지 않은 것을 확인했으면 "
            "--unchanged로 지정하세요 (docs/runbooks/monthly-refresh.md)."
        )


async def run_normalize(
    engine: AsyncEngine, *, unchanged: tuple[str, ...] = (), kinds: Registry | None = None
) -> NormalizeResult:
    """종류별 최신 스냅샷을 정규화하고 검증 결과를 스냅샷에 적는다 (한 트랜잭션).

    새 달·앞 달 스냅샷이 섞이면 반영하지 않고 멈춘다(`check_mixed`, `unchanged` 예외).
    기준율 그룹이 없는 종류(표시 전용)도 함께 정규화한다 — 폐업 처리 급증일은 셈 묶음마다 센다
    (docs/10 §5, ADR-033 개정). `kinds`: 업종 등록표(테스트용). 없으면 저장소 등록표.
    """
    current = registry() if kinds is None else kinds
    declared = tuple(sorted(set(unchanged)))
    async with engine.begin() as conn:
        rows = list(await conn.execute(text(_LATEST)))
        snapshots = [(int(row.id), str(row.license_type)) for row in rows]
        if not snapshots:
            raise NormalizeError(
                "적재된 스냅샷이 없습니다. jobs.ingest_licenses를 먼저 실행하세요."
            )
        check_mixed({str(row.license_type): str(row.status) for row in rows}, declared)
        dongs = [
            (str(code), str(full_name), bool(abolished))
            for code, full_name, abolished in await conn.execute(
                text("SELECT code, full_name, abolished FROM legal_dong")
            )
        ]
        if not dongs:
            raise NormalizeError(
                "legal_dong이 비어 있습니다. jobs.ingest_legal_dong을 먼저 실행하세요."
            )

        raw = await _read_raw(conn, snapshots, current)
        normalized = normalize(raw, LegalDongIndex.from_rows(dongs), kinds=current)

        validations: dict[int, dict[str, Any]] = {}
        for snapshot_id, license_type in snapshots:
            # DV9: 그 종류의 셈 묶음에서 탐지한 급증일 수 (docs/50 §2)
            surge = normalized.surge_count(license_type)
            validations[snapshot_id] = build_validation(
                normalized.stats[license_type],
                await _previous(conn, snapshot_id, license_type),
                surge.cells,
                surge.dates,
            )
        applied = all(validation["passed"] for validation in validations.values())
        if applied:
            await _write(conn, normalized)

        results = []
        for snapshot_id, license_type in snapshots:
            validation = validations[snapshot_id]
            validation["applied"] = applied
            if declared:
                validation["declared_unchanged"] = list(declared)
            if applied:
                status = "validated"
            elif not validation["passed"]:
                status = "failed"
            else:
                # 다른 스냅샷의 실패로 반영하지 못했다. 이 스냅샷의 상태와 기록은 그대로 둔다
                results.append(SnapshotResult(snapshot_id, license_type, "unchanged", validation))
                continue
            await conn.execute(
                text(_SET_VALIDATION),
                {
                    "status": status,
                    "validation": json.dumps(validation, ensure_ascii=False),
                    "id": snapshot_id,
                },
            )
            results.append(SnapshotResult(snapshot_id, license_type, status, validation))
    return NormalizeResult(
        applied=applied,
        snapshots=tuple(results),
        records=len(normalized.records) if applied else 0,
        surge_days=len(normalized.surge_days) if applied else 0,
        declared_unchanged=declared,
    )
