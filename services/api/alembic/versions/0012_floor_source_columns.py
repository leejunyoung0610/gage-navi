"""0012_floor_source_columns: `license_record.floor_source`에 `floor_columns` (docs/04 §2, T-111)

원천이 층을 컬럼으로 따로 주는 종류(미용업·이용업 — 등록표 `floor_columns`)는 주소에서 층을 읽지
못한 기록에만 그 컬럼으로 층을 정하고 `floor_source = 'floor_columns'`로 적는다(docs/10 §3.1).
정규화는 T-131부터 이 값을 만들었고, 그 종류를 적재하는 T-111에서 CHECK에 더한다.

Revision ID: 0012_floor_source_columns
Revises: 0011_license_kind
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0012_floor_source_columns"
down_revision: str | None = "0011_license_kind"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE license_record DROP CONSTRAINT license_record_floor_source_check",
    "ALTER TABLE license_record ADD CONSTRAINT license_record_floor_source_check "
    "CHECK (floor_source IN ('jibun_tail','road_detail','floor_columns'))",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    # 원천 층 컬럼으로 층을 정한 기록이 있으면 내리지 못한다(CHECK 위반으로 멈춘다 — 기록을 지우거나
    # 값을 지어 바꾸지 않는다. 내리려면 그 종류를 먼저 되돌린다)
    op.execute("ALTER TABLE license_record DROP CONSTRAINT license_record_floor_source_check")
    op.execute(
        "ALTER TABLE license_record ADD CONSTRAINT license_record_floor_source_check "
        "CHECK (floor_source IN ('jibun_tail','road_detail'))"
    )
