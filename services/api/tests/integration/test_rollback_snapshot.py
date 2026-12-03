"""월 갱신 되돌리기·다시 적용 (T-114, docs/runbooks/monthly-refresh.md).

업소·관리번호는 모두 가상 예시다.

갱신(A → B) → 되돌리기 → 같은 파일 다시 적용(`--reapply`) 흐름에서 숨김·정정 요청·방문 측정이
그대로 남는지, 되돌린 스냅샷에만 있던 기록이 지워지는지(정정 요청·숨김이 가리키면 남기는지) 본다.
"""

from pathlib import Path

import pytest

from app.location.ingest.license_file import LicenseFileError, ingest_file
from app.location.normalize.rollback import RollbackError, RollbackResult, rollback_snapshots
from tests.integration.test_normalize_licenses import (
    COLUMNS,
    clean_db,  # noqa: F401 — 픽스처
    execute,
    fetch_all,
    general_rows,
    normalize,
    row,
    with_engine,
)
from tests.license_csv import write_csv

NEW_ONLY = 900  # B에만 있는 가상 기록 번호
NEW_ONLY_REFERENCED = 901  # B에만 있고 정정 요청이 가리키는 기록


def _mgmt(number: int) -> str:
    return f"3040000-101-2020-{number:05d}"


def _ingest(url: str, path: Path, *, reapply: bool = False) -> int:
    result = with_engine(
        url, lambda engine: ingest_file(engine, "general_restaurant", path, reapply=reapply)
    )
    return int(result.snapshot_id)


def _rollback(url: str, ids: list[int]) -> RollbackResult:
    result: RollbackResult = with_engine(
        url, lambda engine: rollback_snapshots(engine, ids, "가상 사유")
    )
    return result


def _record(url: str, number: int) -> tuple[int, str] | None:
    rows = fetch_all(url, f"SELECT id, name FROM license_record WHERE mgmt_no = '{_mgmt(number)}'")
    return None if not rows else (int(rows[0][0]), str(rows[0][1]))


def _files(tmp_path: Path) -> tuple[Path, Path]:
    # 행 수 변화가 DV1 한도(5%) 안에 들도록 가상 기록 20건을 더한다(53 → 55행)
    month_a = general_rows() + [row(500 + n) for n in range(20)]
    month_b = [
        row(1, 사업장명="가상식당1 새이름") if r[COLUMNS.index("관리번호")] == _mgmt(1) else r
        for r in month_a
    ]
    month_b += [row(NEW_ONLY), row(NEW_ONLY_REFERENCED)]
    return (
        write_csv(tmp_path / "a.csv", month_a, columns=COLUMNS),
        write_csv(tmp_path / "b.csv", month_b, columns=COLUMNS),
    )


def test_refresh_rollback_and_reapply_keep_operational_data(
    clean_db: str,  # noqa: F811
    tmp_path: Path,
) -> None:
    file_a, file_b = _files(tmp_path)
    snapshot_a = _ingest(clean_db, file_a)
    assert normalize(clean_db).applied
    first_id, first_name = _record(clean_db, 1)  # type: ignore[misc]
    execute(
        clean_db,
        "TRUNCATE correction_request, record_suppression, measure_daily_count CASCADE",
        f"INSERT INTO record_suppression (record_id, reason) VALUES ({first_id}, '가상 사유')",
        "INSERT INTO measure_daily_count (day, event, count) "
        "VALUES ('2026-12-01', 'helpful_yes', 3)",
    )

    # 갱신: 숨긴 기록은 같은 id로 덮어쓰여 계속 숨겨져 있다
    snapshot_b = _ingest(clean_db, file_b)
    assert normalize(clean_db).applied
    assert _record(clean_db, 1) == (first_id, "가상식당1 새이름")
    referenced_id, _ = _record(clean_db, NEW_ONLY_REFERENCED)  # type: ignore[misc]
    new_only_id, _ = _record(clean_db, NEW_ONLY)  # type: ignore[misc]
    execute(
        clean_db,
        "INSERT INTO correction_request (pnu, record_id, kind, message, status) VALUES "
        f"('1121510700100010001', {referenced_id}, 'wrong_info', '가상 메시지', 'open')",
    )
    assert fetch_all(clean_db, "SELECT count(*) FROM record_suppression")[0][0] == 1

    # 되돌리기
    result = _rollback(clean_db, [snapshot_b])
    assert result.restored == (snapshot_a,) and result.normalize.applied
    assert (result.deleted_records, result.kept_referenced_records) == (1, 1)
    assert _record(clean_db, 1) == (first_id, first_name)  # 앞 값, 같은 id
    assert _record(clean_db, NEW_ONLY) is None  # B에만 있던 기록은 지웠다
    assert _record(clean_db, NEW_ONLY_REFERENCED) is not None  # 정정 요청이 가리켜 남겼다
    statuses = dict(fetch_all(clean_db, "SELECT id, status FROM data_snapshot"))
    assert statuses == {snapshot_a: "validated", snapshot_b: "rolled_back"}
    # 운영 데이터는 그대로
    assert fetch_all(clean_db, "SELECT record_id FROM record_suppression") == [(first_id,)]
    assert fetch_all(clean_db, "SELECT record_id, message FROM correction_request") == [
        (referenced_id, "가상 메시지")
    ]
    assert fetch_all(clean_db, "SELECT count FROM measure_daily_count") == [(3,)]

    # 같은 파일을 옵션 없이 다시 적재하면 멈춘다
    with pytest.raises(LicenseFileError, match="--reapply"):
        _ingest(clean_db, file_b)
    # --reapply: 새 스냅샷으로 다시 적재하고 정규화하면 B 내용이 돌아온다
    snapshot_c = _ingest(clean_db, file_b, reapply=True)
    assert snapshot_c not in (snapshot_a, snapshot_b)
    assert normalize(clean_db).applied
    assert _record(clean_db, 1) == (first_id, "가상식당1 새이름")
    back = _record(clean_db, NEW_ONLY)
    assert back is not None and back[0] != new_only_id  # 지웠던 기록은 새 id로 돌아온다
    assert fetch_all(clean_db, "SELECT record_id FROM record_suppression") == [(first_id,)]

    # 다시 되돌리기 (런북 실행 순서: 갱신 → 되돌리기 → 다시 적용 → 되돌리기)
    again = _rollback(clean_db, [snapshot_c])
    assert again.restored == (snapshot_a,)
    assert _record(clean_db, 1) == (first_id, first_name)


def test_rollback_refuses_without_previous_or_non_current_snapshot(
    clean_db: str,  # noqa: F811
    tmp_path: Path,
) -> None:
    file_a, file_b = _files(tmp_path)
    snapshot_a = _ingest(clean_db, file_a)
    assert normalize(clean_db).applied
    with pytest.raises(RollbackError, match="되돌아갈 곳"):
        _rollback(clean_db, [snapshot_a])
    snapshot_b = _ingest(clean_db, file_b)
    assert normalize(clean_db).applied
    with pytest.raises(RollbackError, match="현재 스냅샷"):
        _rollback(clean_db, [snapshot_a])
    # 거절해도 상태는 그대로
    statuses = dict(fetch_all(clean_db, "SELECT id, status FROM data_snapshot"))
    assert statuses == {snapshot_a: "validated", snapshot_b: "validated"}
