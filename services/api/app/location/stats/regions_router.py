"""GET /api/v1/stats/regions?level=sigungu&parent=11 — 홈의 구별 지표 (docs/30 §2, T-124).

정의는 docs/10 §7.5(사전 등록). 3년 내 폐업률은 최신 모형 카드의 `by_region`에서 읽고, 셈 3개
(기록 수·지금 영업 중·기준일 전 한 달 개업·폐업)는 요청 때 이력에 보이는 기록 `H`에서 센다.
순위·점수는 내지 않는다(ADR-005). 쓰기는 없다.
"""

import asyncio
import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from sqlalchemy import text

from app.core.db import get_engine
from app.core.errors import ApiError, ErrorCode, ErrorResponse
from app.core.ratelimit import limit_lookup
from app.core.request_id import current_request_id
from app.core.snapshot import current_card_sql
from app.location.history.build import METHOD_VERSION
from app.location.places.queries import PlaceReader
from app.location.stats.base_rate import MIN_DISPLAY_N
from app.location.stats.card import ModelCardPayload
from app.location.stats.region import Band, RegionRate, previous_month

logger = logging.getLogger(__name__)

router = APIRouter(tags=["stats"])

CACHE_CONTROL = "public, max-age=300"  # docs/30 §1 "캐시"
QUERY_TIMEOUT_SECONDS = 5.0
UNAVAILABLE_MESSAGE = "서비스에 일시적인 문제가 있어요. 잠시 후 다시 시도해 주세요."
EVIDENCE_KEY = "docs/10 §7.5"
SUPPORTED_LEVEL = "sigungu"
SEOUL = "11"
SEOUL_NAME = "서울특별시"
ERROR_RESPONSES: dict[int | str, dict[str, object]] = {
    422: {"model": ErrorResponse},
    429: {"model": ErrorResponse},
    503: {"model": ErrorResponse},
}

_LATEST_CARD = current_card_sql("method_version, payload")  # app/core/snapshot.py
_REGION_NAMES = """
SELECT DISTINCT ON (left(code, 5)) left(code, 5), sigungu FROM legal_dong
WHERE NOT abolished AND code LIKE '11%' AND sigungu IS NOT NULL ORDER BY left(code, 5), code
"""
# 셈 3개 (docs/10 §7.5): 이력에 보이는 기록 `H`, 구 = PNU 앞 5자리
_COUNTS = """
SELECT left(r.pnu, 5) AS code,
  count(*),
  count(*) FILTER (WHERE r.status = 'open'),
  count(*) FILTER (WHERE r.opened_on BETWEEN :first AND :last),
  count(*) FILTER (WHERE r.status = 'closed' AND r.closed_on BETWEEN :first AND :last
                     AND NOT r.bulk_closure),
  count(*) FILTER (WHERE r.status = 'closed' AND r.closed_on BETWEEN :first AND :last
                     AND r.bulk_closure)
FROM license_record r
WHERE r.pnu IS NOT NULL AND NOT r.no_fixed_place
  AND NOT EXISTS (SELECT 1 FROM record_suppression x WHERE x.record_id = r.id)
GROUP BY code
"""


class ClosureRate(BaseModel):
    status: Literal["ok", "insufficient_sample"]
    n: int
    rate: Decimal | None
    ci: tuple[Decimal, Decimal] | None
    band: Band | None


class Counts(BaseModel):
    records: int
    open_now: int
    opened_in_month: int
    closed_in_month: int
    closed_bulk_excluded: int


class RegionItem(BaseModel):
    code: str
    name: str
    closure_rate: ClosureRate | None
    counts: Counts | None


class ClosureRateBasis(BaseModel):
    snapshot_label: str
    as_of: date
    cohort_from: date
    cohort_to: date
    excluded_floor_scales: list[str]
    min_n: int


class CountBasis(BaseModel):
    data_as_of: date
    month: str  # YYYY-MM


class RegionsData(BaseModel):
    level: str
    parent: str
    method_version: str
    evidence_key: str
    closure_rate_basis: ClosureRateBasis | None
    count_basis: CountBasis | None
    seoul: RegionItem
    regions: list[RegionItem]


class RegionsMeta(BaseModel):
    request_id: str


class RegionsResponse(BaseModel):
    data: RegionsData
    meta: RegionsMeta


@dataclass(frozen=True)
class Snapshot:
    """DB에서 읽은 값 (테스트가 바꿔 끼운다)."""

    card: tuple[str, Any] | None  # (method_version, payload)
    names: list[tuple[str, str]]  # (구 코드, 이름)
    as_of: date | None
    # (코드, 기록, 영업 중, 개업, 폐업, 급증일 폐업)
    counts: list[tuple[str, int, int, int, int, int]]


async def _read() -> Snapshot:
    async with asyncio.timeout(QUERY_TIMEOUT_SECONDS):
        async with get_engine().connect() as conn:
            card = (await conn.execute(text(_LATEST_CARD))).one_or_none()
            names = [(str(c), str(n)) for c, n in await conn.execute(text(_REGION_NAMES))]
            as_of = await PlaceReader(conn).as_of()
            counts: list[tuple[str, int, int, int, int, int]] = []
            if as_of is not None:
                first, last = previous_month(as_of)
                rows = await conn.execute(text(_COUNTS), {"first": first, "last": last})
                counts = [
                    (str(r[0]), int(r[1]), int(r[2]), int(r[3]), int(r[4]), int(r[5])) for r in rows
                ]
    return Snapshot(
        card=None if card is None else (str(card[0]), card[1]),
        names=names,
        as_of=as_of,
        counts=counts,
    )


def closure_rate(value: RegionRate, band: Band | None) -> ClosureRate:
    """표본 하한(200) 미만이면 값 대신 상태만 (docs/10 §7.5)."""
    if value.n < MIN_DISPLAY_N:
        return ClosureRate(status="insufficient_sample", n=value.n, rate=None, ci=None, band=None)
    return ClosureRate(status="ok", n=value.n, rate=value.rate, ci=value.ci, band=band)


def _sum_counts(rows: list[Counts]) -> Counts:
    return Counts(
        records=sum(c.records for c in rows),
        open_now=sum(c.open_now for c in rows),
        opened_in_month=sum(c.opened_in_month for c in rows),
        closed_in_month=sum(c.closed_in_month for c in rows),
        closed_bulk_excluded=sum(c.closed_bulk_excluded for c in rows),
    )


def assemble(snapshot: Snapshot) -> RegionsData:
    method_version = METHOD_VERSION
    rate_basis = None
    seoul_rate: ClosureRate | None = None
    rates: dict[str, ClosureRate] = {}
    if snapshot.card is not None:
        method_version = snapshot.card[0]
        card = ModelCardPayload.model_validate(snapshot.card[1])
        if card.by_region is not None:
            rate_basis = ClosureRateBasis(
                snapshot_label=card.data.snapshot_label,
                as_of=card.data.as_of,
                cohort_from=card.data.cohort_from,
                cohort_to=card.data.cohort_to,
                excluded_floor_scales=card.by_region.excluded_floor_scales,
                min_n=MIN_DISPLAY_N,
            )
            seoul_rate = closure_rate(card.by_region.seoul, None)
            rates = {row.code: closure_rate(row, row.band) for row in card.by_region.sigungu}

    count_basis = None
    per_code: dict[str, Counts] = {}
    seoul_counts: Counts | None = None
    if snapshot.as_of is not None:
        first, _ = previous_month(snapshot.as_of)
        count_basis = CountBasis(data_as_of=snapshot.as_of, month=first.strftime("%Y-%m"))
        per_code = {
            code: Counts(
                records=records,
                open_now=open_now,
                opened_in_month=opened,
                closed_in_month=closed,
                closed_bulk_excluded=bulk,
            )
            for code, records, open_now, opened, closed, bulk in snapshot.counts
        }
        seoul_counts = _sum_counts(list(per_code.values()))

    zero = Counts(
        records=0, open_now=0, opened_in_month=0, closed_in_month=0, closed_bulk_excluded=0
    )
    regions = [
        RegionItem(
            code=code,
            name=name,
            closure_rate=rates.get(code) if rate_basis is not None else None,
            counts=None if count_basis is None else per_code.get(code, zero),
        )
        for code, name in sorted(snapshot.names)
    ]
    return RegionsData(
        level=SUPPORTED_LEVEL,
        parent=SEOUL,
        method_version=method_version,
        evidence_key=EVIDENCE_KEY,
        closure_rate_basis=rate_basis,
        count_basis=count_basis,
        seoul=RegionItem(code=SEOUL, name=SEOUL_NAME, closure_rate=seoul_rate, counts=seoul_counts),
        regions=regions,
    )


@router.get("/stats/regions", dependencies=[Depends(limit_lookup)], responses=ERROR_RESPONSES)
async def get_regions(response: Response, level: str, parent: str) -> RegionsResponse:
    fields: dict[str, str] = {}
    if level != SUPPORTED_LEVEL:
        fields["level"] = "unsupported_value"
    if parent != SEOUL:
        fields["parent"] = "unsupported_value"
    if fields:
        raise ApiError(
            ErrorCode.VALIDATION_ERROR, "지원하지 않는 지역 단위예요.", {"fields": fields}
        )
    try:
        data = assemble(await _read())
    except Exception as exc:
        logger.warning("stats: regions lookup failed (%s)", type(exc).__name__)
        raise ApiError(ErrorCode.SERVICE_UNAVAILABLE, UNAVAILABLE_MESSAGE) from None
    response.headers["Cache-Control"] = CACHE_CONTROL
    return RegionsResponse(data=data, meta=RegionsMeta(request_id=current_request_id()))
