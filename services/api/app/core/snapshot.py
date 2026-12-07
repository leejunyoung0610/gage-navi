"""현재 스냅샷·기준일·모형 카드를 고르는 곳 한 군데 (T-114, docs/04 `data_snapshot.status`).

- **현재 스냅샷** = 종류별로 `status = 'validated'`인 것 중 id가 가장 큰 것. 되돌린 스냅샷
  (`rolled_back`, `jobs.rollback_snapshot`)과 검증 실패(`failed`)·적재만 된 것(`loaded`)은 빠진다
- **기준일** = **기준율 그룹 종류**(DB 등록표 사본 `license_kind.base_rate_group`이 있는 종류)의
  현재 스냅샷들의 `source_updated_max` 중 가장 이른 값의 서울 날짜. 그런 현재 스냅샷이 하나도 없으면
  (표시 전용 종류만 있는 DB) 모든 종류의 현재 스냅샷으로 정한다 (docs/10 §7.0·§7.1, docs/30 §2).
  표시 전용 종류의 현재 스냅샷이 앞 달이어도(검증 실패로 지난 값을 둔 달, `--unchanged`) 기준일과
  카드 달이 당겨지지 않는다 — 기준일은 통계의 기본 기준일이고 통계는 기준율 그룹 기록만 쓴다
  (T-140, 2026-12-08 구현 중 정함 — 사용자 확인 필요. T-111의 "모든 종류"를 바꿨다)
- **현재 모형 카드** = W0이 아닌 카드 중 `snapshot_label`이 현재 기준일의 달(`YYYY-MM`) **이하**인
  것 중 가장 늦은 달(같으면 id가 큰 것). 카드 저장은 (snapshot_label, method_version) upsert라
  id로 고르면 되돌린 뒤 다시 계산한 앞 달 카드보다 되돌린 달 카드가 골라진다.
  갱신 중(정규화 뒤, 기준율 계산 전)에는 앞 달 카드가 그대로 쓰인다 — 응답의
  `snapshot_label`·`as_of`가 그 사실을 보여 준다(ADR-004). 바탕 스냅샷에 되돌린 것이 있는
  카드는 고르지 않는다(T-127)

정규화 대상 고르기(`normalize/job.py` `_LATEST` — 종류별 최신 loaded·validated)는 "다음에 정규화할
스냅샷"이라 여기와 뜻이 다르다. 그쪽도 `rolled_back`은 빠진다.
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

DISPLAY_TZ = ZoneInfo("Asia/Seoul")

CURRENT_SNAPSHOTS_SQL = """
SELECT DISTINCT ON (license_type) id, license_type, source_updated_max
FROM data_snapshot WHERE status = 'validated'
ORDER BY license_type, id DESC
"""

# 기준일을 정하는 현재 스냅샷: 기준율 그룹 종류의 것. 없으면 모든 종류 (위 docstring).
# 종류 코드를 적지 않고 DB 등록표 사본(`license_kind`, `jobs.sync_license_kinds`)의 값으로 가른다
_AS_OF_EXPR = """
CASE WHEN bool_or(kind.base_rate_group IS NOT NULL)
  THEN min(current_snapshot.source_updated_max) FILTER (WHERE kind.base_rate_group IS NOT NULL)
  ELSE min(current_snapshot.source_updated_max) END
"""
_AS_OF_FROM = f"""
FROM ({CURRENT_SNAPSHOTS_SQL}) current_snapshot
LEFT JOIN license_kind kind ON kind.code = current_snapshot.license_type
"""

AS_OF_SQL = f"SELECT {_AS_OF_EXPR} {_AS_OF_FROM}"

# 현재 기준일의 달 (`YYYY-MM`, 서울 날짜). 현재 스냅샷이 없으면 NULL → 카드도 없다
_CURRENT_LABEL_SQL = (
    f"SELECT to_char(({_AS_OF_EXPR}) AT TIME ZONE 'Asia/Seoul', 'YYYY-MM') {_AS_OF_FROM}"
)


# 바탕 스냅샷 중 하나라도 되돌린(rolled_back) 카드 (T-127). 바탕 기록 없는 카드는 해당 없음
ROLLED_BACK_BASE_SQL = """
EXISTS (
  SELECT 1 FROM jsonb_array_elements_text(CASE
    WHEN jsonb_typeof(model_card.payload->'data'->'snapshot_ids') = 'array'
    THEN model_card.payload->'data'->'snapshot_ids' ELSE '[]'::jsonb END) AS base(id)
  JOIN data_snapshot d ON d.id = base.id::bigint
  WHERE d.status = 'rolled_back'
)
"""


def current_card_sql(columns: str) -> str:
    """현재 모형 카드 한 행을 읽는 SQL (`columns`는 코드가 정한 열 목록 — 사용자 값이 아니다).

    바탕 스냅샷에 되돌린 것이 있는 카드는 고르지 않는다(T-127 — 되돌린 뒤 같은 달 고친 파일로
    다시 갱신하면 정규화 직후 같은 라벨의 무효 카드가 골라지던 경우).
    """
    return (
        f"SELECT {columns} FROM model_card "
        "WHERE method_version <> 'w0' "
        f"AND snapshot_label <= ({_CURRENT_LABEL_SQL}) "
        f"AND NOT {ROLLED_BACK_BASE_SQL} "
        "ORDER BY snapshot_label DESC, id DESC LIMIT 1"
    )


async def current_as_of(conn: AsyncConnection) -> date | None:
    earliest: datetime | None = (await conn.execute(text(AS_OF_SQL))).scalar()
    return None if earliest is None else earliest.astimezone(DISPLAY_TZ).date()
