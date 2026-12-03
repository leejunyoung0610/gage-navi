"""0010_snapshot_rolled_back: `data_snapshot.status`에 `rolled_back` (docs/04-data-model.md §2)

운영자가 월 갱신을 되돌린 스냅샷을 표시한다(T-114, `jobs.rollback_snapshot`). 원본 행은 남기고
"현재 스냅샷"과 정규화 대상에서만 빠진다.

Revision ID: 0010_snapshot_rolled_back
Revises: 0009_measure
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0010_snapshot_rolled_back"
down_revision: str | None = "0009_measure"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE data_snapshot DROP CONSTRAINT data_snapshot_status_check",
    "ALTER TABLE data_snapshot ADD CONSTRAINT data_snapshot_status_check "
    "CHECK (status IN ('loaded','validated','failed','rolled_back'))",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    # 되돌린 스냅샷이 있으면 내리지 못한다(값을 지어 바꾸지 않는다)
    op.execute("ALTER TABLE data_snapshot DROP CONSTRAINT data_snapshot_status_check")
    op.execute(
        "ALTER TABLE data_snapshot ADD CONSTRAINT data_snapshot_status_check "
        "CHECK (status IN ('loaded','validated','failed'))"
    )
