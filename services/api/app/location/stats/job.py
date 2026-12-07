"""기준율·모형 카드 계산: `license_record` → `base_rate`·`model_card` (docs/10 §7.2·§7.3).

결론 유지 판정이 깨지면 두 테이블을 바꾸지 않는다. 같은 입력이면 같은 결과가 된다.
기준율 그룹(`food3`) 종류의 기록과 스냅샷만 쓴다 — 표시 전용 종류(기준율 그룹 없음)는 계산에도
바탕 스냅샷(`data.snapshot_ids`)에도 들어가지 않는다(docs/10 §7.0, ADR-033 개정).
"""

from dataclasses import dataclass, replace
from datetime import date

import pandas as pd
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.core.snapshot import CURRENT_SNAPSHOTS_SQL
from app.location.history.build import METHOD_VERSION
from app.location.history.job import default_as_of
from app.location.kinds import Registry, base_rate_kinds
from app.location.stats import w0
from app.location.stats.card import Computation, compute, compute_w0, quantize

METHOD_VERSIONS = (METHOD_VERSION, w0.METHOD_VERSION)

_COLUMNS = (
    "id",
    "license_type",
    "pnu",
    "floor",
    "status",
    "opened_on",
    "closed_on",
    "bulk_closure",
    "stale_suspect",
    "stale_area_match",
    "no_fixed_place",
    "biz_category",
    "area_m2",
    "sigungu_code",
    "suppressed",
)
_RECORDS = """
SELECT r.id, r.license_type, r.pnu, r.floor, r.status, r.opened_on, r.closed_on, r.bulk_closure,
       r.stale_suspect, r.stale_area_match, r.no_fixed_place, r.biz_category, r.area_m2,
       r.sigungu_code, s.record_id IS NOT NULL
FROM license_record r
LEFT JOIN record_suppression s ON s.record_id = r.id
WHERE r.license_type = ANY(:kinds)
ORDER BY r.id
"""
# 기록 순서를 id로 고정한다(T-111): 로지스틱 적합 등의 부동소수 결과는 마지막 자리가 행 순서에
# 따라 달라질 수 있는데, 순서 없이 읽으면 다른 종류 기록의 갱신(미갱신 표시 UPDATE 등)으로 물리적
# 순서가 바뀐다. 정규화가 종류 코드 순으로 기록을 넣으므로 기준율 그룹 기록끼리의 id 순서는 다른
# 종류와 상관없다
_W0_COLUMNS = (
    "id",
    "status",
    "opened_on",
    "closed_on",
    "area_m2",
    "biz_category",
    "jibun_addr",
    "road_addr",
)
# 시군구 이름: 폐지되지 않은 법정동의 이름이 뒤에 와서 우선한다
_SIGUNGU = """
SELECT DISTINCT left(code, 5), sigungu, abolished FROM legal_dong
WHERE sigungu IS NOT NULL ORDER BY abolished DESC
"""
# 구 목록 (docs/10 §7.5): 폐지되지 않은 서울 법정동의 시군구 코드
REGIONS_SQL = """
SELECT DISTINCT left(code, 5) FROM legal_dong
WHERE NOT abolished AND code LIKE '11%' AND sigungu IS NOT NULL ORDER BY 1
"""
_DELETE_RATES = """
DELETE FROM base_rate
WHERE snapshot_label = :snapshot_label AND method_version = :method_version
  AND license_group = :license_group
"""
_INSERT_RATE = """
INSERT INTO base_rate (snapshot_label, method_version, scope_code, license_group, floor_scale,
                       prior_bucket, n, events, rate, ci_low, ci_high, cohort_from, cohort_to)
VALUES (:snapshot_label, :method_version, :scope_code, :license_group, :floor_scale,
        :prior_bucket, :n, :events, :rate, :ci_low, :ci_high, :cohort_from, :cohort_to)
"""
_UPSERT_CARD = """
INSERT INTO model_card (snapshot_label, method_version, payload)
VALUES (:snapshot_label, :method_version, CAST(:payload AS JSONB))
ON CONFLICT (snapshot_label, method_version)
DO UPDATE SET payload = EXCLUDED.payload, created_at = now()
"""


_EXISTING_CARD_IDS = """
SELECT payload->'data'->'snapshot_ids' FROM model_card
WHERE snapshot_label = :snapshot_label AND method_version = :method_version
"""


@dataclass(frozen=True)
class BaseRateResult:
    as_of: date
    computation: Computation
    saved: bool  # 판정이 깨지거나 바탕 스냅샷이 다른 같은 라벨 카드가 있으면 저장하지 않는다
    # 같은 라벨·버전 카드가 다른 바탕 스냅샷으로 계산돼 있어 저장하지 않은 이유 (T-114)
    conflict: str | None = None
    replaced_unrecorded: bool = False  # 바탕 스냅샷 기록이 없는(T-114 전) 카드를 덮어썼다
    # 바탕에 되돌린 스냅샷이 있어 무효로 보고 덮어쓴 카드의 바탕 (T-127). 덮어쓰지 않았으면 None
    replaced_rolled_back: list[int] | None = None

    @property
    def holds(self) -> bool:
        robustness = self.computation.card.robustness
        return robustness is None or robustness.holds


async def _frame(conn: AsyncConnection, columns: tuple[str, ...], where: str = "") -> pd.DataFrame:
    rows = (
        await conn.execute(text(f"SELECT {', '.join(columns)} FROM license_record {where}"))
    ).all()
    return pd.DataFrame(rows, columns=list(columns))


async def _save(conn: AsyncConnection, computation: Computation) -> None:
    key = {
        "snapshot_label": computation.card.data.snapshot_label,
        "method_version": computation.method_version,
    }
    await conn.execute(text(_DELETE_RATES), {**key, "license_group": computation.license_group})
    rows = [
        {
            **key,
            "license_group": computation.license_group,
            "scope_code": item.scope_code,
            "floor_scale": item.floor_scale,
            "prior_bucket": item.rate.bucket,
            "n": item.rate.n,
            "events": item.rate.events,
            "rate": quantize(item.rate.rate),
            "ci_low": quantize(item.rate.ci_low),
            "ci_high": quantize(item.rate.ci_high),
            "cohort_from": computation.cohort_from,
            "cohort_to": computation.cohort_to,
        }
        for item in computation.rates
    ]
    if rows:
        await conn.execute(text(_INSERT_RATE), rows)
    payload = computation.card.model_dump_json(by_alias=True)
    await conn.execute(text(_UPSERT_CARD), {**key, "payload": payload})


async def compute_base_rates(
    engine: AsyncEngine,
    method_version: str = METHOD_VERSION,
    as_of: date | None = None,
    *,
    kinds: Registry | None = None,
) -> BaseRateResult:
    """기준율과 모형 카드를 계산하고, 판정이 유지되면 저장한다.

    `as_of`를 주지 않으면 스냅샷의 데이터 기준일을 쓴다. `w0`는 기준일이 고정이다(docs/10 §7.4).
    `kinds`: 업종 등록표(테스트용). 없으면 저장소 등록표.
    """
    if method_version not in METHOD_VERSIONS:
        raise ValueError(f"method_version은 {METHOD_VERSIONS} 중 하나여야 합니다: {method_version}")
    async with engine.begin() as conn:
        if method_version == w0.METHOD_VERSION:
            as_of = w0.AS_OF
            general = await _frame(conn, _W0_COLUMNS, "WHERE license_type = 'general_restaurant'")
            computation = compute_w0(general)
        else:
            if as_of is None:
                as_of = await default_as_of(conn)
            stats_kinds = list(base_rate_kinds(kinds))
            records = pd.DataFrame(
                (await conn.execute(text(_RECORDS), {"kinds": stats_kinds})).all(),
                columns=list(_COLUMNS),
            )
            labels = {str(code): str(name) for code, name, _ in await conn.execute(text(_SIGUNGU))}
            regions = [str(code) for (code,) in await conn.execute(text(REGIONS_SQL))]
            computation = compute(records, as_of, labels, regions)
            # 계산 바탕 = 기준율 그룹 종류의 현재 스냅샷 (docs/10 §7.3)
            ids = sorted(
                int(r.id)
                for r in await conn.execute(text(CURRENT_SNAPSHOTS_SQL))
                if str(r.license_type) in stats_kinds
            )
            card = computation.card
            computation = replace(
                computation,
                card=card.model_copy(
                    update={"data": card.data.model_copy(update={"snapshot_ids": ids})}
                ),
            )
        robustness = computation.card.robustness
        saved = robustness is None or robustness.holds
        check = await _snapshot_conflict(conn, computation)
        if check.conflict is not None:
            saved = False
        if check.rolled_back_base is not None:
            data = computation.card.data.model_copy(
                update={"replaced_snapshot_ids": check.rolled_back_base}
            )
            computation = replace(
                computation, card=computation.card.model_copy(update={"data": data})
            )
        if saved:
            await _save(conn, computation)
    return BaseRateResult(
        as_of=as_of,
        computation=computation,
        saved=saved,
        conflict=check.conflict,
        replaced_unrecorded=check.unrecorded and saved,
        replaced_rolled_back=check.rolled_back_base if saved else None,
    )


@dataclass(frozen=True)
class _CardCheck:
    conflict: str | None = None  # 저장하지 않는 이유
    unrecorded: bool = False  # 기존 카드에 바탕 기록이 없다(T-114 전)
    rolled_back_base: list[int] | None = None  # 기존 카드의 바탕(되돌린 스냅샷이 섞여 무효, T-127)


_ROLLED_BACK_IDS = "SELECT id FROM data_snapshot WHERE id = ANY(:ids) AND status = 'rolled_back'"


async def _snapshot_conflict(conn: AsyncConnection, computation: Computation) -> _CardCheck:
    """같은 (snapshot_label, method_version) 카드와 바탕 스냅샷을 견준다 (docs/10 §7.3).

    - 기존 카드가 없거나 바탕이 같으면 저장한다
    - 기존 카드에 바탕 기록이 없으면(T-114 전) 덮어쓴다(`unrecorded`)
    - 기존 카드의 바탕에 되돌린 스냅샷이 있으면 무효로 보고 덮어쓴다(`rolled_back_base`, T-127)
    - 바탕이 모두 되돌리지 않은 다른 계산이면 저장하지 않는다(`conflict`)
    """
    ids = computation.card.data.snapshot_ids
    if ids is None:  # W0 재현 모드 — 스냅샷과 무관하게 고정
        return _CardCheck()
    row = (
        await conn.execute(
            text(_EXISTING_CARD_IDS),
            {
                "snapshot_label": computation.card.data.snapshot_label,
                "method_version": computation.method_version,
            },
        )
    ).first()
    if row is None:
        return _CardCheck()
    if row[0] is None:
        return _CardCheck(unrecorded=True)
    existing = sorted(int(i) for i in row[0])
    if existing == ids:
        return _CardCheck()
    rolled_back = list(await conn.execute(text(_ROLLED_BACK_IDS), {"ids": existing}))
    if rolled_back:
        return _CardCheck(rolled_back_base=existing)
    return _CardCheck(
        conflict=(
            f"{computation.card.data.snapshot_label} 카드가 이미 스냅샷 {existing}로 계산돼 "
            f"있어요(지금 스냅샷 {ids}). 같은 라벨에 다른 계산을 넣지 않으려고 저장하지 않았어요 "
            "(ADR-004 — `--unchanged`로 한 종류를 앞 달로 둔 달이거나 같은 달에 다시 받은 "
            "파일이에요. "
            "docs/runbooks/monthly-refresh.md)"
        )
    )
