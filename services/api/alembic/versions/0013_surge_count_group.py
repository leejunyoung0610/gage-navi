"""0013_surge_count_group: `closure_surge_day`에 셈 묶음 `count_group` (docs/04 §2, T-111)

폐업 처리 급증일을 셈 묶음(기준율 그룹, 기준율 그룹이 없는 종류는 모두 `display_only`)마다 따로
센다(docs/10 §5, 2026-12-07 사용자 결정). 같은 관할·같은 날이 두 묶음에서 함께 급증일일 수 있어
기본 키에 셈 묶음을 넣는다. 이 마이그레이션 전의 행은 식품 3종만 적재하던 때(ADR-033 통계 범위
가드) 식품 3종으로 센 것이라 `food3`으로 채운다. 기본값도 `food3`이다 — 셈 묶음을 적지 않는 쓰기
(이 마이그레이션 전에 쓴 도구·시험 자료)는 지금까지처럼 식품 3종 행이다. 정규화 잡은 늘 적는다.

Revision ID: 0013_surge_count_group
Revises: 0012_floor_source_columns
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0013_surge_count_group"
down_revision: str | None = "0012_floor_source_columns"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 이 마이그레이션 전의 행이 센 셈 묶음 (식품 3종 — 0011까지는 다른 종류를 적재하지 못했다)
EXISTING_GROUP = "food3"

UPGRADE_STATEMENTS: tuple[str, ...] = (
    f"ALTER TABLE closure_surge_day ADD COLUMN count_group TEXT NOT NULL DEFAULT '{EXISTING_GROUP}'",
    "ALTER TABLE closure_surge_day DROP CONSTRAINT closure_surge_day_pkey",
    "ALTER TABLE closure_surge_day ADD CONSTRAINT closure_surge_day_pkey "
    "PRIMARY KEY (count_group, jurisdiction_code, closed_on)",
)

# 식품 3종 밖 셈 묶음의 행이 있으면 내리지 않는다 (지우거나 합치지 않는다)
_GUARD = f"""
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM closure_surge_day WHERE count_group <> '{EXISTING_GROUP}') THEN
    RAISE EXCEPTION '0013을 내릴 수 없어요: closure_surge_day에 {EXISTING_GROUP} 밖 셈 묶음의 행이 있어요. '
      '표시 전용 종류를 먼저 되돌리고 다시 정규화하세요 (docs/04 §2)';
  END IF;
END $$
"""


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute(_GUARD)
    op.execute("ALTER TABLE closure_surge_day DROP CONSTRAINT closure_surge_day_pkey")
    op.execute(
        "ALTER TABLE closure_surge_day ADD CONSTRAINT closure_surge_day_pkey "
        "PRIMARY KEY (jurisdiction_code, closed_on)"
    )
    op.execute("ALTER TABLE closure_surge_day DROP COLUMN count_group")
