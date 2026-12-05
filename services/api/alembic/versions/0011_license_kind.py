"""0011_license_kind: 업종(인허가 종류) 등록표 테이블과 외래 키 (docs/04 §2, ADR-033, T-130)

인허가 종류를 `CHECK` 목록 대신 `license_kind` 테이블로 관리한다. 종류를 더할 때 마이그레이션이
필요 없게 하려는 것이다. 정본은 저장소 등록표(`app/location/license_kinds.toml`)이고 이 테이블은
`jobs.sync_license_kinds`가 옮긴 사본이다. 지금 3종 행을 함께 넣어 동기화 전에도 기존 데이터가
그대로 유효하다(값은 이 시점 등록표와 같다 — 테스트가 확인).

Revision ID: 0011_license_kind
Revises: 0010_snapshot_rolled_back
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0011_license_kind"
down_revision: str | None = "0010_snapshot_rolled_back"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FOOD3_TYPES = "('general_restaurant','rest_restaurant','bakery')"

UPGRADE_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE license_kind (
      code            TEXT PRIMARY KEY CHECK (code ~ '^[a-z][a-z0-9_]*$'),
      name            TEXT NOT NULL,
      group_code      TEXT NOT NULL,
      base_rate_group TEXT,
      dataset         TEXT,
      active          BOOLEAN NOT NULL DEFAULT true,
      updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    INSERT INTO license_kind (code, name, group_code, base_rate_group, dataset, active) VALUES
      ('general_restaurant', '일반음식점', 'food', 'food3', '15045016', true),
      ('rest_restaurant', '휴게음식점', 'food', 'food3', '15006730', true),
      ('bakery', '제과점영업', 'food', 'food3', '15044973', true)
    """,
    "ALTER TABLE data_snapshot DROP CONSTRAINT data_snapshot_license_type_check",
    "ALTER TABLE license_record DROP CONSTRAINT license_record_license_type_check",
    "ALTER TABLE data_snapshot ADD CONSTRAINT data_snapshot_license_type_fkey "
    "FOREIGN KEY (license_type) REFERENCES license_kind(code)",
    "ALTER TABLE license_record ADD CONSTRAINT license_record_license_type_fkey "
    "FOREIGN KEY (license_type) REFERENCES license_kind(code)",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    # 식품 3종 밖 종류의 데이터가 있으면 CHECK를 되돌리지 못하고 멈춘다(값을 지어 바꾸지 않는다)
    op.execute("ALTER TABLE license_record DROP CONSTRAINT license_record_license_type_fkey")
    op.execute("ALTER TABLE data_snapshot DROP CONSTRAINT data_snapshot_license_type_fkey")
    op.execute(
        "ALTER TABLE license_record ADD CONSTRAINT license_record_license_type_check "
        f"CHECK (license_type IN {FOOD3_TYPES})"
    )
    op.execute(
        "ALTER TABLE data_snapshot ADD CONSTRAINT data_snapshot_license_type_check "
        f"CHECK (license_type IN {FOOD3_TYPES})"
    )
    op.execute("DROP TABLE license_kind")
