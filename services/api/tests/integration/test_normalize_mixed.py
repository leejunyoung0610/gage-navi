"""정규화가 새 달·앞 달 스냅샷이 섞이면 멈추기와 `--unchanged` 예외 (T-114).

값은 모두 가상 예시다.
"""

from pathlib import Path

import pytest

from app.location.ingest.license_file import ingest_file
from app.location.normalize.job import NormalizeError, NormalizeResult, run_normalize
from tests.integration.test_normalize_licenses import (
    COLUMNS,
    clean_db,  # noqa: F401 — 픽스처
    fetch_all,
    general_rows,
    rest_rows,
    row,
    with_engine,
)
from tests.license_csv import write_csv


def _ingest(url: str, kind: str, path: Path) -> tuple[int, bool]:
    result = with_engine(url, lambda engine: ingest_file(engine, kind, path))
    return int(result.snapshot_id), bool(result.skipped)


def _normalize(url: str, unchanged: tuple[str, ...] = ()) -> NormalizeResult:
    result: NormalizeResult = with_engine(
        url, lambda engine: run_normalize(engine, unchanged=unchanged)
    )
    return result


def _month(tmp_path: Path) -> tuple[Path, Path, Path]:
    general_a = general_rows() + [row(500 + n) for n in range(20)]
    general_b = general_a + [row(900)]  # 새 달: 한 건 늘었다
    return (
        write_csv(tmp_path / "g_a.csv", general_a, columns=COLUMNS),
        write_csv(tmp_path / "g_b.csv", general_b, columns=COLUMNS),
        write_csv(tmp_path / "r.csv", rest_rows(), columns=COLUMNS),  # 휴게는 두 달 같은 파일
    )


def test_mixed_new_and_old_snapshots_are_refused_without_unchanged(
    clean_db: str,  # noqa: F811
    tmp_path: Path,
) -> None:
    g_a, g_b, r = _month(tmp_path)
    _ingest(clean_db, "general_restaurant", g_a)
    rest_id, _ = _ingest(clean_db, "rest_restaurant", r)
    assert _normalize(clean_db).applied

    new_general, _ = _ingest(clean_db, "general_restaurant", g_b)
    same_rest, skipped = _ingest(clean_db, "rest_restaurant", r)
    assert (same_rest, skipped) == (rest_id, True)  # 바뀌지 않은 파일 → 예전 스냅샷

    before = fetch_all(clean_db, "SELECT count(*) FROM license_record")[0][0]
    with pytest.raises(NormalizeError, match="rest_restaurant"):
        _normalize(clean_db)
    # 아무것도 바뀌지 않았다
    assert fetch_all(clean_db, "SELECT count(*) FROM license_record")[0][0] == before
    assert (
        dict(fetch_all(clean_db, "SELECT id, status FROM data_snapshot"))[new_general] == "loaded"
    )


def test_unchanged_declared_type_lets_normalize_proceed_and_is_recorded(
    clean_db: str,  # noqa: F811
    tmp_path: Path,
) -> None:
    g_a, g_b, r = _month(tmp_path)
    _ingest(clean_db, "general_restaurant", g_a)
    rest_id, _ = _ingest(clean_db, "rest_restaurant", r)
    assert _normalize(clean_db).applied
    new_general, _ = _ingest(clean_db, "general_restaurant", g_b)
    _ingest(clean_db, "rest_restaurant", r)

    result = _normalize(clean_db, unchanged=("rest_restaurant",))
    assert result.applied
    assert result.declared_unchanged == ("rest_restaurant",)
    recorded = dict(
        fetch_all(
            clean_db,
            "SELECT id, validation->'normalize'->'declared_unchanged' FROM data_snapshot",
        )
    )
    assert recorded[new_general] == ["rest_restaurant"]
    assert recorded[rest_id] == ["rest_restaurant"]


def test_unchanged_for_a_new_file_is_refused(
    clean_db: str,  # noqa: F811
    tmp_path: Path,
) -> None:
    g_a, g_b, r = _month(tmp_path)
    _ingest(clean_db, "general_restaurant", g_a)
    _ingest(clean_db, "rest_restaurant", r)
    assert _normalize(clean_db).applied
    _ingest(clean_db, "general_restaurant", g_b)
    _ingest(clean_db, "rest_restaurant", r)
    # 새로 적재된(general) 종류를 바뀌지 않았다고 하면 틀린 지정이다
    with pytest.raises(NormalizeError, match="general_restaurant"):
        _normalize(clean_db, unchanged=("general_restaurant", "rest_restaurant"))


def test_first_load_and_rerun_are_not_mixed(
    clean_db: str,  # noqa: F811
    tmp_path: Path,
) -> None:
    g_a, _, r = _month(tmp_path)
    _ingest(clean_db, "general_restaurant", g_a)
    _ingest(clean_db, "rest_restaurant", r)
    assert _normalize(clean_db).applied  # 모두 loaded
    assert _normalize(clean_db).applied  # 모두 validated (같은 스냅샷으로 다시 실행)
