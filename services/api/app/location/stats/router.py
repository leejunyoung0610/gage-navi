"""GET /api/v1/stats/model-card — 방법론·홈 데이터 (docs/30 §2, docs/40 §4.1·§4.9, T-034·T-107).

모형 카드(`model_card`)와 검색 일치율(`search_match_result`), 데이터 규모(`coverage`)를
함께 준다. 기준율 그룹의 업종 이름(`base_rate_kinds`)과 이력에 보이는 기록의 업종 이름
(`coverage.license_kinds`, T-111)은 저장소 등록표에서 만든다(T-132). 쓰기는 없다.
"""

import asyncio
import logging
from collections.abc import Iterable
from datetime import date
from typing import Any

from fastapi import APIRouter, Response
from pydantic import BaseModel
from sqlalchemy import text

from app.address.search_match import SearchMatchPayload
from app.core.db import get_engine
from app.core.errors import ApiError, ErrorCode, ErrorResponse
from app.core.request_id import current_request_id
from app.core.snapshot import current_card_sql
from app.location.kind_out import LicenseKindOut, kind_out, license_kinds_out
from app.location.kinds import registry
from app.location.places.queries import PlaceReader
from app.location.stats.card import LICENSE_TYPES, ModelCardPayload

logger = logging.getLogger(__name__)

router = APIRouter(tags=["stats"])

CACHE_CONTROL = "public, max-age=300"  # docs/30 §1 "캐시"
QUERY_TIMEOUT_SECONDS = 5.0
UNAVAILABLE_MESSAGE = "서비스에 일시적인 문제가 있어요. 잠시 후 다시 시도해 주세요."

# 기준율 카드와 같은 카드: W0 재현 카드가 아닌 것 중 가장 최근 (docs/30 `base_rate`)
_LATEST_CARD = current_card_sql("method_version, payload")  # app/core/snapshot.py
_LATEST_SEARCH_MATCH = "SELECT payload FROM search_match_result ORDER BY id DESC LIMIT 1"

# 홈의 데이터 규모 (docs/30 `coverage`, T-107): 이력에 보이는 기록 `H`(docs/10 §7.1)의
# 건수와 필지 수. 장소 응답과 같은 집합이다
_COVERAGE = """
SELECT count(*), coalesce(sum(n), 0) FROM (
  SELECT r.pnu, count(*) AS n FROM license_record r
  WHERE r.pnu IS NOT NULL AND NOT r.no_fixed_place
    AND NOT EXISTS (SELECT 1 FROM record_suppression x WHERE x.record_id = r.id)
  GROUP BY r.pnu
) per_parcel
"""


# 이력에 보이는 기록 `H`에 기록이 있는 종류 (docs/30 `coverage.license_kinds`, T-111). DB 등록표
# 사본의 종류마다 고유 키 `(license_type, mgmt_no)` 색인으로 한 건만 찾는다(표 전체를 훑지 않는다)
_COVERAGE_KINDS = """
SELECT k.code FROM license_kind k
WHERE EXISTS (
  SELECT 1 FROM license_record r
  WHERE r.license_type = k.code AND r.pnu IS NOT NULL AND NOT r.no_fixed_place
    AND NOT EXISTS (SELECT 1 FROM record_suppression x WHERE x.record_id = r.id)
)
"""


# 방법론의 기록 수 계산 식 (docs/30 `record_breakdown`, T-109):
# record_count = total − without_pnu − no_fixed_place + 둘 다 − suppressed
_BREAKDOWN = """
SELECT count(*),
  count(*) FILTER (WHERE r.pnu IS NULL),
  count(*) FILTER (WHERE r.no_fixed_place),
  count(*) FILTER (WHERE r.pnu IS NULL AND r.no_fixed_place),
  count(*) FILTER (WHERE r.pnu IS NOT NULL AND NOT r.no_fixed_place
    AND EXISTS (SELECT 1 FROM record_suppression x WHERE x.record_id = r.id))
FROM license_record r
"""


class RecordBreakdown(BaseModel):
    total: int
    without_pnu: int
    no_fixed_place: int
    without_pnu_and_no_fixed_place: int
    suppressed: int


class Coverage(BaseModel):
    record_count: int
    parcel_count: int
    data_as_of: date
    record_breakdown: RecordBreakdown
    # `H`에 기록이 있는 업종, 등록표 순서 — 홈·방법론 범위 문구 (docs/40 §13.6, T-111)
    license_kinds: list[LicenseKindOut]


class ModelCardData(BaseModel):
    method_version: str | None  # 모형 카드가 없으면 null
    model_card: ModelCardPayload | None
    # 기준율 그룹(food3)의 업종, 등록표 순서 = `model_card.sensitivity.license_type`의 키 (T-132)
    base_rate_kinds: list[LicenseKindOut]
    search_match: SearchMatchPayload | None
    coverage: Coverage | None  # 검증된 스냅샷이 없으면 null


class StatsMeta(BaseModel):
    request_id: str


class ModelCardResponse(BaseModel):
    data: ModelCardData
    meta: StatsMeta


def base_rate_kinds() -> list[LicenseKindOut]:
    """방법론 "인허가 종류별" 표의 행 순서·이름 (docs/30 `base_rate_kinds`, docs/40 §4.9).

    `LICENSE_TYPES`는 등록표 food3 구성원이고 `LicenseTypeOut`의 필드와 같다(테스트로 검사).
    """
    current = registry()
    return [kind_out(current.get(code), current) for code in LICENSE_TYPES]


def _coverage_kinds(codes: Iterable[str]) -> list[LicenseKindOut]:
    """`coverage.license_kinds`: 등록표 순서, 등록표에 없는 종류는 뺀다.

    장소 응답 `license_kinds`와 같은 규칙이다(docs/30 §2).
    """
    kinds, missing = license_kinds_out(codes)
    if missing:
        logger.warning("stats: license kind not in registry (%s)", ", ".join(missing))
    return kinds


async def _read() -> tuple[tuple[str, Any] | None, Any | None, Coverage | None]:
    async with asyncio.timeout(QUERY_TIMEOUT_SECONDS):
        async with get_engine().connect() as conn:
            card = (await conn.execute(text(_LATEST_CARD))).one_or_none()
            match = (await conn.execute(text(_LATEST_SEARCH_MATCH))).scalar()
            as_of = await PlaceReader(conn).as_of()
            coverage = None
            if as_of is not None:
                parcels, records = (await conn.execute(text(_COVERAGE))).one()
                total, no_pnu, no_fixed, both, hidden = (await conn.execute(text(_BREAKDOWN))).one()
                kind_codes = (await conn.execute(text(_COVERAGE_KINDS))).scalars().all()
                coverage = Coverage(
                    record_count=int(records),
                    parcel_count=int(parcels),
                    data_as_of=as_of,
                    record_breakdown=RecordBreakdown(
                        total=int(total),
                        without_pnu=int(no_pnu),
                        no_fixed_place=int(no_fixed),
                        without_pnu_and_no_fixed_place=int(both),
                        suppressed=int(hidden),
                    ),
                    license_kinds=_coverage_kinds(kind_codes),
                )
    return (None if card is None else (str(card[0]), card[1])), match, coverage


@router.get("/stats/model-card", responses={503: {"model": ErrorResponse}})
async def get_model_card(response: Response) -> ModelCardResponse:
    try:
        card, match, coverage = await _read()
        data = ModelCardData(
            method_version=None if card is None else card[0],
            model_card=None if card is None else ModelCardPayload.model_validate(card[1]),
            base_rate_kinds=base_rate_kinds(),
            search_match=None if match is None else SearchMatchPayload.model_validate(match),
            coverage=coverage,
        )
    except Exception as exc:
        logger.warning("stats: model card lookup failed (%s)", type(exc).__name__)
        raise ApiError(ErrorCode.SERVICE_UNAVAILABLE, UNAVAILABLE_MESSAGE) from None
    response.headers["Cache-Control"] = CACHE_CONTROL
    return ModelCardResponse(data=data, meta=StatsMeta(request_id=current_request_id()))
