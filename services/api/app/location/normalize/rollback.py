"""월 갱신 되돌리기 (T-114, docs/runbooks/monthly-refresh.md, docs/04 `data_snapshot.status`).

1. 고른 스냅샷(종류별 현재 스냅샷이어야 한다)을 `rolled_back`으로 표시한다.
   그 종류에 앞선 `validated` 스냅샷이 없으면 멈춘다(되돌아갈 곳이 없다)
2. 정규화를 다시 돌린다(`run_normalize`) — 앞 스냅샷이 다시 "최신"이 되고, 두 스냅샷에
   모두 있는 기록은 `(license_type, mgmt_no)` upsert로 앞 값으로 돌아간다. `id`가 그대로라
   숨김·정정 요청이 유지된다. 정규화가 반영되지 않으면(검증 실패) 1의 표시를 되돌리고 멈춘다.
   이 정규화는 T-140 전과 같이 모두 반영하거나 하나도 반영하지 않는다
   (`hold_back_display_only=False`) — 표시 전용 종류의 실패를 따로 두면 되돌리기가 고르지 않은
   종류의 스냅샷을 `failed`로 만들고 그 종류를 더 앞 스냅샷으로 돌린다. 섞임 검사도 표시 전용
   예외 없이 해서, 새로 적재만 된 표시 전용 스냅샷이 되돌리기에 딸려 반영되지 않는다
3. 되돌린 스냅샷에만 있던 기록(`last_snapshot_id`가 되돌린 스냅샷으로 남은 것)을 지운다.
   정정 요청이나 숨김이 가리키는 기록은 남기고 건수를 돌려준다

정정 요청·숨김·방문 측정(`measure_daily_count`)·관리자 테이블은 읽기만 하고 바꾸지 않는다.
그 뒤 단계(미갱신 표시 → 층 이력 → 기준율 → 웹 재생성)는 런북대로 이어 돌린다.
"""

import json
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.location.normalize.job import NormalizeResult, run_normalize

ROLLED_BACK = "rolled_back"


class RollbackError(Exception):
    pass


@dataclass(frozen=True)
class RollbackResult:
    rolled_back: tuple[int, ...]
    restored: tuple[int, ...]  # 다시 현재가 된 앞 스냅샷
    normalize: NormalizeResult
    deleted_records: int
    kept_referenced_records: int  # 되돌린 스냅샷에만 있었지만 정정 요청·숨김이 가리켜 남긴 기록


_CURRENT = """
SELECT DISTINCT ON (license_type) id, license_type FROM data_snapshot
WHERE status = 'validated' ORDER BY license_type, id DESC
"""
_PREVIOUS = """
SELECT id FROM data_snapshot
WHERE license_type = :license_type AND status = 'validated' AND id < :id
ORDER BY id DESC LIMIT 1
"""
_MARK = """
UPDATE data_snapshot
SET status = :status,
    validation = validation || jsonb_build_object('rollback', CAST(:note AS jsonb))
WHERE id = ANY(:ids)
"""
_REFERENCED = """
EXISTS (SELECT 1 FROM correction_request c WHERE c.record_id = r.id)
OR EXISTS (SELECT 1 FROM record_suppression s WHERE s.record_id = r.id)
"""
_COUNT_KEPT = f"""
SELECT count(*) FROM license_record r
WHERE r.last_snapshot_id = ANY(:ids) AND ({_REFERENCED})
"""
_DELETE = f"""
DELETE FROM license_record r
WHERE r.last_snapshot_id = ANY(:ids) AND NOT ({_REFERENCED})
"""


async def rollback_snapshots(
    engine: AsyncEngine, snapshot_ids: list[int], reason: str
) -> RollbackResult:
    if not snapshot_ids:
        raise RollbackError("되돌릴 스냅샷 번호를 하나 이상 주세요.")
    ids = sorted(set(snapshot_ids))
    async with engine.begin() as conn:
        current = {int(row.id): str(row.license_type) for row in await conn.execute(text(_CURRENT))}
        restored = []
        for snapshot_id in ids:
            if snapshot_id not in current:
                raise RollbackError(
                    f"스냅샷 #{snapshot_id}은 종류별 현재 스냅샷(validated 중 가장 최근)이 "
                    "아니에요. "
                    f"현재 스냅샷: {sorted(current)}"
                )
            previous = (
                await conn.execute(
                    text(_PREVIOUS), {"license_type": current[snapshot_id], "id": snapshot_id}
                )
            ).scalar()
            if previous is None:
                raise RollbackError(
                    f"스냅샷 #{snapshot_id}({current[snapshot_id]}) 앞에 validated 스냅샷이 없어 "
                    "되돌아갈 곳이 없어요."
                )
            restored.append(int(previous))
        note = json.dumps({"reason": reason}, ensure_ascii=False)
        await conn.execute(text(_MARK), {"status": ROLLED_BACK, "note": note, "ids": ids})

    normalize = await run_normalize(engine, hold_back_display_only=False)
    if not normalize.applied:
        # 앞 스냅샷으로 다시 정규화하지 못했다 — 표시를 되돌리고 멈춘다(기록은 바뀌지 않았다)
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "UPDATE data_snapshot SET status = 'validated', "
                    "validation = validation - 'rollback' WHERE id = ANY(:ids)"
                ),
                {"ids": ids},
            )
        raise RollbackError("앞 스냅샷으로 정규화하지 못해 되돌리기를 취소했어요(검증 실패).")

    async with engine.begin() as conn:
        kept = int((await conn.execute(text(_COUNT_KEPT), {"ids": ids})).scalar_one())
        deleted = (await conn.execute(text(_DELETE), {"ids": ids})).rowcount
    return RollbackResult(
        rolled_back=tuple(ids),
        restored=tuple(sorted(restored)),
        normalize=normalize,
        deleted_records=int(deleted),
        kept_referenced_records=kept,
    )
