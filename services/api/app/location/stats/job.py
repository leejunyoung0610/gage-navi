"""기준율·모형 카드 계산: `license_record` → `base_rate`·`model_card` (docs/10 §7.2·§7.3).

결론 유지 판정이 깨지면 두 테이블을 바꾸지 않는다. 같은 입력이면 같은 결과가 된다.
"""

from dataclasses import dataclass, replace
from datetime import date

import pandas as pd
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.core.snapshot import CURRENT_SNAPSHOTS_SQL
from app.location.history.build import METHOD_VERSION
from app.location.history.job import default_as_of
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
"""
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
    engine: AsyncEngine, method_version: str = METHOD_VERSION, as_of: date | None = None
) -> BaseRateResult:
    """기준율과 모형 카드를 계산하고, 판정이 유지되면 저장한다.

    `as_of`를 주지 않으면 스냅샷의 데이터 기준일을 쓴다. `w0`는 기준일이 고정이다(docs/10 §7.4).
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
            records = pd.DataFrame(
                (await conn.execute(text(_RECORDS))).all(), columns=list(_COLUMNS)
            )
            labels = {str(code): str(name) for code, name, _ in await conn.execute(text(_SIGUNGU))}
            regions = [str(code) for (code,) in await conn.execute(text(REGIONS_SQL))]
            computation = compute(records, as_of, labels, regions)
            ids = sorted(int(r.id) for r in await conn.execute(text(CURRENT_SNAPSHOTS_SQL)))
            card = computation.card
            computation = replace(
                computation,
                card=card.model_copy(
                    update={"data": card.data.model_copy(update={"snapshot_ids": ids})}
                ),
            )
        robustness = computation.card.robustness
        saved = robustness is None or robustness.holds
        conflict, replaced = await _snapshot_conflict(conn, computation)
        if conflict is not None:
            saved = False
        if saved:
            await _save(conn, computation)
    return BaseRateResult(
        as_of=as_of,
        computation=computation,
        saved=saved,
        conflict=conflict,
        replaced_unrecorded=replaced and saved,
    )


async def _snapshot_conflict(
    conn: AsyncConnection, computation: Computation
) -> tuple[str | None, bool]:
    """같은 (snapshot_label, method_version) 카드의 바탕 스냅샷이 지금과 다르면 이유 (docs/10 §7.3).

    돌려주는 두 번째 값: 기존 카드에 바탕 기록이 없어(T-114 전) 덮어쓰게 되는가.
    """
    ids = computation.card.data.snapshot_ids
    if ids is None:  # W0 재현 모드 — 스냅샷과 무관하게 고정
        return None, False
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
        return None, False
    existing = row[0]
    if existing is None:
        return None, True
    if sorted(int(i) for i in existing) == ids:
        return None, False
    return (
        f"{computation.card.data.snapshot_label} 카드가 이미 스냅샷 {sorted(existing)}로 계산돼 "
        f"있어요(지금 스냅샷 {ids}). 같은 라벨에 다른 계산을 넣지 않으려고 저장하지 않았어요 "
        "(ADR-004 — `--unchanged`로 한 종류를 앞 달로 둔 달이거나 같은 달에 다시 받은 파일이에요. "
        "docs/runbooks/monthly-refresh.md)",
        False,
    )
