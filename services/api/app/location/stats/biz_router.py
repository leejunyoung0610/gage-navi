"""GET /api/v1/stats/biz-categories?parent=11 — 홈의 업종 구역 (docs/30 §2, T-119).

정의는 docs/10 §7.6(사전 등록). 3년 내 폐업률·절반이 닫기까지 기간은 최신 모형 카드의
`by_biz_category`에서 읽고, 지금 영업 중 수와 각주 대상은 요청 때 이력에 보이는 기록 `H`에서 센다.
업종 순서는 칩 규칙(서울 지금 영업 중 수 많은 순 5개, 원천 분류상 기타 제외 + 나머지 이름순)뿐이다.
폐업률·생존 기간으로 정렬하지 않고 순위·점수를 내지 않는다(ADR-005). 쓰기는 없다.
"""

import asyncio
import logging
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from sqlalchemy import text

from app.core.db import get_engine
from app.core.errors import ApiError, ErrorCode, ErrorResponse
from app.core.ratelimit import limit_lookup
from app.core.request_id import current_request_id
from app.location.history.build import METHOD_VERSION, SINCE
from app.location.kinds import base_rate_kinds
from app.location.places.queries import PlaceReader
from app.location.stats.base_rate import CONVENIENCE_STORE, MIN_DISPLAY_N
from app.location.stats.biz_category import BizClosureRate, BizSurvival
from app.location.stats.card import ModelCardPayload
from app.location.stats.regions_router import _LATEST_CARD, _REGION_NAMES

logger = logging.getLogger(__name__)

router = APIRouter(tags=["stats"])

CACHE_CONTROL = "public, max-age=300"  # docs/30 §1 "캐시"
QUERY_TIMEOUT_SECONDS = 5.0
UNAVAILABLE_MESSAGE = "서비스에 일시적인 문제가 있어요. 잠시 후 다시 시도해 주세요."
EVIDENCE_KEY = "docs/10 §7.6"
SEOUL = "11"
FEATURED = 5  # 상위 칩 수 (docs/40 §4.1)
OTHER = "기타"  # 원문 값이 이것이거나 "기타 "로 시작하는 업태 (docs/10 §7.6, 2026-12-03 개정)
RECENT_DAYS = 3652  # 최근 10년
RARE_SHARE = Decimal("0.01")  # 최근 10년 개업이 이 비율 미만이면 각주
ERROR_RESPONSES: dict[int | str, dict[str, object]] = {
    422: {"model": ErrorResponse},
    429: {"model": ErrorResponse},
    503: {"model": ErrorResponse},
}

# 이력에 보이는 기록 `H` (docs/10 §7.5) 중 기준율 그룹 기록, 업태 빈 기록 제외.
# 업종 칩마다 기준율 코호트의 폐업률이 붙으므로 표시 전용 종류의 업태는 넣지 않는다
# (docs/10 §7.0·§7.6)
_COUNTS = """
SELECT r.biz_category, left(r.pnu, 5) AS code,
  count(*),
  count(*) FILTER (WHERE r.status = 'open'),
  count(*) FILTER (WHERE r.opened_on >= :recent_from)
FROM license_record r
WHERE r.pnu IS NOT NULL AND NOT r.no_fixed_place AND r.biz_category IS NOT NULL
  AND r.license_type = ANY(:kinds)
  AND NOT EXISTS (SELECT 1 FROM record_suppression x WHERE x.record_id = r.id)
GROUP BY r.biz_category, code
"""

RateStatus = Literal["ok", "insufficient_sample", "excluded_from_base_rate"]
SurvivalStatus = Literal["ok", "not_reached", "insufficient_sample", "excluded_from_base_rate"]


class BizClosureRateItem(BaseModel):
    status: RateStatus
    n: int
    rate: Decimal | None
    ci: tuple[Decimal, Decimal] | None
    opened_year_min: int | None
    opened_year_max: int | None


class BizSurvivalItem(BaseModel):
    status: SurvivalStatus
    n: int
    median_days: int | None
    ci_days: tuple[int | None, int | None] | None
    opened_year_min: int | None
    opened_year_max: int | None


class OpenNow(BaseModel):
    seoul: int
    by_region: dict[str, int]


class BizCategoryItem(BaseModel):
    name: str
    featured: bool
    is_other: bool
    rare_recent: bool | None
    closure_rate: BizClosureRateItem | None
    survival: BizSurvivalItem | None
    open_now: OpenNow | None


class BizRateBasis(BaseModel):
    snapshot_label: str
    as_of: date
    closure_cohort_from: date
    closure_cohort_to: date
    survival_cohort_from: date
    survival_cohort_to: date
    excluded_floor_scales: list[str]
    min_n: int


class BizCountBasis(BaseModel):
    data_as_of: date
    recent_from: date


class BizCategoriesData(BaseModel):
    parent: str
    method_version: str
    evidence_key: str
    rate_basis: BizRateBasis | None
    count_basis: BizCountBasis | None
    region_codes: list[str]
    categories: list[BizCategoryItem]


class BizCategoriesMeta(BaseModel):
    request_id: str


class BizCategoriesResponse(BaseModel):
    data: BizCategoriesData
    meta: BizCategoriesMeta


@dataclass(frozen=True)
class Snapshot:
    """DB에서 읽은 값 (테스트가 바꿔 끼운다)."""

    card: tuple[str, Any] | None  # (method_version, payload)
    region_codes: list[str]
    as_of: date | None
    # (업태, 구 코드, 기록, 영업 중, 최근 10년 개업)
    counts: list[tuple[str, str, int, int, int]]


def recent_from(as_of: date) -> date:
    return as_of - timedelta(days=RECENT_DAYS)


async def _read() -> Snapshot:
    async with asyncio.timeout(QUERY_TIMEOUT_SECONDS):
        async with get_engine().connect() as conn:
            card = (await conn.execute(text(_LATEST_CARD))).one_or_none()
            codes = sorted({str(c) for c, _ in await conn.execute(text(_REGION_NAMES))})
            as_of = await PlaceReader(conn).as_of()
            counts: list[tuple[str, str, int, int, int]] = []
            if as_of is not None:
                params = {"recent_from": recent_from(as_of), "kinds": list(base_rate_kinds())}
                rows = await conn.execute(text(_COUNTS), params)
                counts = [(str(r[0]), str(r[1]), int(r[2]), int(r[3]), int(r[4])) for r in rows]
    return Snapshot(
        card=None if card is None else (str(card[0]), card[1]),
        region_codes=codes,
        as_of=as_of,
        counts=counts,
    )


def closure_rate_item(name: str, value: BizClosureRate | None) -> BizClosureRateItem:
    if name == CONVENIENCE_STORE:
        return BizClosureRateItem(
            status="excluded_from_base_rate",
            n=0,
            rate=None,
            ci=None,
            opened_year_min=None,
            opened_year_max=None,
        )
    n = 0 if value is None else value.n
    if value is None or n < MIN_DISPLAY_N:
        return BizClosureRateItem(
            status="insufficient_sample",
            n=n,
            rate=None,
            ci=None,
            opened_year_min=None,
            opened_year_max=None,
        )
    return BizClosureRateItem(
        status="ok",
        n=n,
        rate=value.rate,
        ci=value.ci,
        opened_year_min=value.opened_year_min,
        opened_year_max=value.opened_year_max,
    )


def survival_item(name: str, value: BizSurvival | None) -> BizSurvivalItem:
    if name == CONVENIENCE_STORE:
        return BizSurvivalItem(
            status="excluded_from_base_rate",
            n=0,
            median_days=None,
            ci_days=None,
            opened_year_min=None,
            opened_year_max=None,
        )
    n = 0 if value is None else value.n
    if value is None or n < MIN_DISPLAY_N:
        return BizSurvivalItem(
            status="insufficient_sample",
            n=n,
            median_days=None,
            ci_days=None,
            opened_year_min=None,
            opened_year_max=None,
        )
    return BizSurvivalItem(
        status="ok" if value.median_days is not None else "not_reached",
        n=n,
        median_days=value.median_days,
        ci_days=value.ci_days,
        opened_year_min=value.opened_year_min,
        opened_year_max=value.opened_year_max,
    )


def is_other(name: str) -> bool:
    """원천 분류상 기타: 원문 값이 `기타`이거나 `기타 `로 시작 (이름 목록이 아니라 규칙으로)."""
    return name == OTHER or name.startswith(OTHER + " ")


def chip_order(open_seoul: dict[str, int], names: list[str]) -> tuple[list[str], list[str]]:
    """(상위 칩, 더 보기). 상위 = 서울 지금 영업 중 수 많은 순(같으면 이름순) 최대 5개,
    원천 분류상 기타 제외. 더 보기 = 나머지 이름순. 폐업률·생존 기간은 순서에 쓰지 않는다."""
    candidates = sorted(
        (n for n in names if not is_other(n)), key=lambda n: (-open_seoul.get(n, 0), n)
    )
    featured = candidates[:FEATURED]
    rest = sorted(n for n in names if n not in featured)
    return featured, rest


def assemble(snapshot: Snapshot) -> BizCategoriesData:
    method_version = METHOD_VERSION
    rate_basis: BizRateBasis | None = None
    rates: dict[str, BizClosureRate] = {}
    survivals: dict[str, BizSurvival] = {}
    if snapshot.card is not None:
        method_version = snapshot.card[0]
        card = ModelCardPayload.model_validate(snapshot.card[1])
        if card.by_biz_category is not None:
            rate_basis = BizRateBasis(
                snapshot_label=card.data.snapshot_label,
                as_of=card.data.as_of,
                closure_cohort_from=card.data.cohort_from,
                closure_cohort_to=card.data.cohort_to,
                survival_cohort_from=SINCE,
                survival_cohort_to=card.data.as_of,
                excluded_floor_scales=card.by_biz_category.excluded_floor_scales,
                min_n=MIN_DISPLAY_N,
            )
            for row in card.by_biz_category.categories:
                rates[row.biz_category] = row.closure_rate
                survivals[row.biz_category] = row.survival

    codes = snapshot.region_codes
    count_basis = None
    records: dict[str, int] = {}
    recent: dict[str, int] = {}
    open_by: dict[str, dict[str, int]] = {}
    if snapshot.as_of is not None:
        count_basis = BizCountBasis(
            data_as_of=snapshot.as_of, recent_from=recent_from(snapshot.as_of)
        )
        for name, code, total, open_now, recent_n in snapshot.counts:
            records[name] = records.get(name, 0) + total
            recent[name] = recent.get(name, 0) + recent_n
            region = open_by.setdefault(name, dict.fromkeys(codes, 0))
            region[code] = region.get(code, 0) + open_now
    # 서울 = 구 목록의 합 (구 합 = 서울, docs/10 §7.6). 목록 밖 PNU 앞 5자리는 세지 않는다
    open_seoul = {name: sum(by[c] for c in codes) for name, by in open_by.items()}
    names = sorted(records) if snapshot.as_of is not None else sorted(rates)
    featured, rest = chip_order(open_seoul, names) if count_basis else ([], names)

    def item(name: str, is_featured: bool) -> BizCategoryItem:
        return BizCategoryItem(
            name=name,
            featured=is_featured,
            is_other=is_other(name),
            rare_recent=None
            if count_basis is None
            else Decimal(recent.get(name, 0)) < RARE_SHARE * Decimal(records[name]),
            closure_rate=None if rate_basis is None else closure_rate_item(name, rates.get(name)),
            survival=None if rate_basis is None else survival_item(name, survivals.get(name)),
            open_now=None
            if count_basis is None
            else OpenNow(seoul=open_seoul[name], by_region={c: open_by[name][c] for c in codes}),
        )

    return BizCategoriesData(
        parent=SEOUL,
        method_version=method_version,
        evidence_key=EVIDENCE_KEY,
        rate_basis=rate_basis,
        count_basis=count_basis,
        region_codes=codes,
        categories=[item(n, True) for n in featured] + [item(n, False) for n in rest],
    )


@router.get(
    "/stats/biz-categories", dependencies=[Depends(limit_lookup)], responses=ERROR_RESPONSES
)
async def get_biz_categories(response: Response, parent: str) -> BizCategoriesResponse:
    if parent != SEOUL:
        raise ApiError(
            ErrorCode.VALIDATION_ERROR,
            "지원하지 않는 지역 단위예요.",
            {"fields": {"parent": "unsupported_value"}},
        )
    try:
        data = assemble(await _read())
    except Exception as exc:
        logger.warning("stats: biz categories lookup failed (%s)", type(exc).__name__)
        raise ApiError(ErrorCode.SERVICE_UNAVAILABLE, UNAVAILABLE_MESSAGE) from None
    response.headers["Cache-Control"] = CACHE_CONTROL
    return BizCategoriesResponse(data=data, meta=BizCategoriesMeta(request_id=current_request_id()))
