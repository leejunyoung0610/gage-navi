"""업종 등록표 → DB `license_kind` 동기화 (ADR-033, T-130, docs/04 §2).

등록표(`license_kinds.toml`)의 종류를 `license_kind`에 넣거나 고친다. 같은 등록표로 다시 실행하면
아무것도 바뀌지 않는다. 등록표에서 빠진 종류는 데이터(스냅샷·기록)가 가리키지 않을 때만 지우고,
가리키면 아무것도 바꾸지 않고 멈춘다(한 트랜잭션).
"""

from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.location.kinds import LicenseKind, Registry


class KindSyncError(RuntimeError):
    """데이터가 가리키는 종류를 등록표에서 뺐다."""


@dataclass(frozen=True)
class SyncResult:
    inserted: tuple[str, ...]
    updated: tuple[str, ...]
    deleted: tuple[str, ...]
    unchanged: tuple[str, ...]


_LOCK = "LOCK TABLE license_kind IN SHARE ROW EXCLUSIVE MODE"
_EXISTING = (
    "SELECT code, name, group_code, base_rate_group, dataset, active "
    "FROM license_kind ORDER BY code"
)
_INSERT = """
INSERT INTO license_kind (code, name, group_code, base_rate_group, dataset, active)
VALUES (:code, :name, :group_code, :base_rate_group, :dataset, :active)
"""
_UPDATE = """
UPDATE license_kind
SET name = :name, group_code = :group_code, base_rate_group = :base_rate_group,
    dataset = :dataset, active = :active, updated_at = now()
WHERE code = :code
"""
# license_raw는 외래 키가 없지만 원본 행은 늘 같은 종류의 스냅샷과 함께 적재되고 스냅샷은 지우지
# 않으므로, 스냅샷 검사가 원본 행도 지킨다(license_raw는 커서 종류만으로 훑지 않는다, docs/04 §2)
_REFERENCED = """
SELECT EXISTS (SELECT 1 FROM data_snapshot WHERE license_type = :code)
    OR EXISTS (SELECT 1 FROM license_record WHERE license_type = :code)
"""
_DELETE = "DELETE FROM license_kind WHERE code = :code"


def _row(kind: LicenseKind) -> dict[str, object]:
    return {
        "code": kind.code,
        "name": kind.name,
        "group_code": kind.group,
        "base_rate_group": kind.base_rate_group,
        "dataset": kind.dataset,
        "active": kind.active,
    }


async def sync_kinds(engine: AsyncEngine, registry: Registry) -> SyncResult:
    inserted: list[str] = []
    updated: list[str] = []
    unchanged: list[str] = []
    async with engine.begin() as conn:
        await conn.execute(text(_LOCK))
        existing = {
            str(row.code): {
                "code": str(row.code),
                "name": row.name,
                "group_code": row.group_code,
                "base_rate_group": row.base_rate_group,
                "dataset": row.dataset,
                "active": row.active,
            }
            for row in await conn.execute(text(_EXISTING))
        }

        wanted = {kind.code for kind in registry.kinds}
        removed = sorted(set(existing) - wanted)
        referenced = [
            code
            for code in removed
            if (await conn.execute(text(_REFERENCED), {"code": code})).scalar_one()
        ]
        if referenced:
            raise KindSyncError(
                "데이터(스냅샷·기록)가 가리키는 종류를 등록표에서 뺄 수 없어요: "
                f"{', '.join(referenced)}. 적재만 멈추려면 active = false로 두세요."
            )

        for kind in registry.kinds:
            row = _row(kind)
            if kind.code not in existing:
                await conn.execute(text(_INSERT), row)
                inserted.append(kind.code)
            elif existing[kind.code] != row:
                await conn.execute(text(_UPDATE), row)
                updated.append(kind.code)
            else:
                unchanged.append(kind.code)
        for code in removed:
            await conn.execute(text(_DELETE), {"code": code})

    return SyncResult(
        inserted=tuple(inserted),
        updated=tuple(updated),
        deleted=tuple(removed),
        unchanged=tuple(unchanged),
    )
