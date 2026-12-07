"""표시 전용 종류의 검증 실패를 따로 (T-140, 2026-12-08 사용자 결정 — docs/50 §2).

표시 전용 종류(기준율 그룹 없음)의 새 스냅샷이 DV에 실패하면 그 스냅샷만 `failed`로 두고 그 종류는
지난 반영 값을 유지하며 식품 3종은 반영된다. 기준율 그룹 종류가 실패하면 지금처럼 아무것도 반영하지
않는다. 화면 기준일(`data_as_of`)은 기준율 그룹 종류의 현재 스냅샷으로 정해 표시 전용 종류가 늦어도
당겨지지 않는다.

시험용 등록표 = 저장소 등록표 + 기준율 그룹이 없는 **가상 예시 종류** 두 개(`virtual_shop`,
`virtual_shop2` — 파일 형식은 식품 3종과 같다). 업소·주소·관리번호·데이터셋 번호는 모두 가상 예시다.

급증일 셈 묶음: 마포구 2020-03-09에 `virtual_shop` 20건 + `virtual_shop2` 10건 폐업이 있어 두 종류를
합쳐야(30건) 셈 묶음 `display_only`의 급증일이 된다. 실패하는 새 달 파일은 그 20건의 폐업일을 흩어
둔다. 실패한 종류를 빼고 세거나 실패한 파일로 센 값을 쓰면 급증일이 사라지고 `virtual_shop2`의
`bulk_closure`가 바뀐다 — 지난 반영 스냅샷으로 다시 정규화해야 그대로다.
"""

from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core import snapshot
from app.location.ingest.license_file import ingest_file
from app.location.kinds import DISPLAY_ONLY, FOOD3, REGISTRY_PATH, parse_registry
from app.location.kinds_sync import sync_kinds
from app.location.normalize.job import HeldBack, NormalizeError, NormalizeResult, run_normalize
from tests.integration.test_normalize_licenses import (
    COLUMNS,
    clean_db,  # noqa: F401 — 픽스처
    execute,
    fetch_all,
    general_rows,
    rest_rows,
    row,
    with_engine,
)
from tests.license_csv import write_csv

# 저장소 등록표 + 가상 예시 표시 전용 종류 두 개 (데이터셋 번호도 가상 예시)
KINDS = parse_registry(
    REGISTRY_PATH.read_text("utf-8")
    + """
[[group]]
code = "virtual_group"
name = "가상 예시 묶음"
shape = "star"

[[kind]]
code = "virtual_shop"
name = "가상예시상점업"
dataset = "99999999"
group = "virtual_group"
active = true

[[kind]]
code = "virtual_shop2"
name = "가상예시상점업2"
dataset = "99999999"
group = "virtual_group"
active = true
"""
)
UPDATED = COLUMNS.index("데이터갱신시점")
NAME = COLUMNS.index("사업장명")
STATUS = COLUMNS.index("영업상태명")
CLOSED_ON = COLUMNS.index("폐업일자")
SURGE_DAY = "2020-03-09"
NEW_MONTH = "2026-12-02 22:00:00"  # 새 달 파일의 데이터갱신시점 (가상 예시)
MAPO = {"개방자치단체코드": "3130000", "지번주소": "서울특별시 마포구 서교동 2-2 가상빌딩 2층"}


def _shop(number: int, prefix: str, **values: str) -> list[str]:
    return row(
        number, 관리번호=f"{prefix}-{number:05d}", 사업장명=f"{prefix} 상점{number}", **values
    )


def shop_rows() -> list[list[str]]:
    """virtual_shop: 영업 중 2건 + 마포구 평소 하루 2건(4일) + 2020-03-09 20건 폐업."""
    rows = [_shop(1, "가상예시A"), _shop(2, "가상예시A")]
    days = [f"2020-03-0{day}" for day in range(1, 5) for _ in range(2)] + [SURGE_DAY] * 20
    for day in days:
        rows.append(_shop(len(rows) + 1, "가상예시A", 영업상태명="폐업", 폐업일자=day, **MAPO))
    return rows


def shop2_rows() -> list[list[str]]:
    """virtual_shop2: 영업 중 1건 + 2020-03-09 마포구 10건 폐업."""
    rows = [_shop(1, "가상예시B")]
    rows += [
        _shop(n, "가상예시B", 영업상태명="폐업", 폐업일자="2020-03-09", **MAPO)
        for n in range(2, 12)
    ]
    return rows


def _new_month(rows: list[list[str]]) -> list[list[str]]:
    return [[*r[:UPDATED], NEW_MONTH, *r[UPDATED + 1 :]] for r in rows]


def _renamed(rows: list[list[str]], index: int, name: str) -> list[list[str]]:
    rows = [list(r) for r in rows]
    rows[index][NAME] = name
    return rows


def month_a(tmp_path: Path) -> dict[str, Path]:
    folder = tmp_path / "a"
    folder.mkdir(parents=True, exist_ok=True)
    return {
        "general_restaurant": write_csv(folder / "g.csv", general_rows(), columns=COLUMNS),
        "rest_restaurant": write_csv(folder / "r.csv", rest_rows(), columns=COLUMNS),
        "virtual_shop": write_csv(folder / "s.csv", shop_rows(), columns=COLUMNS),
        "virtual_shop2": write_csv(folder / "s2.csv", shop2_rows(), columns=COLUMNS),
    }


def month_b(tmp_path: Path, *, failing: tuple[str, ...] = (), name: str = "b") -> dict[str, Path]:
    """새 달 파일: 데이터갱신시점이 새 달이고 기록 하나씩 이름이 바뀌었다. `failing` 종류는 표에
    없는 영업상태 값(DV5 실패) 한 건을 담고 2020-03-09 폐업을 하루씩 흩어 둔다(행 수는 같다)."""
    folder = tmp_path / name
    folder.mkdir(parents=True, exist_ok=True)
    general = general_rows()
    general[0] = row(1, 영업상태명="폐업", 폐업일자="2026-09-30")
    rows = {
        "general_restaurant": general,
        "rest_restaurant": _renamed(rest_rows(), 0, "가상 휴게 새이름"),
        "virtual_shop": _renamed(shop_rows(), 0, "가상예시A 새이름"),
        "virtual_shop2": _renamed(shop2_rows(), 0, "가상예시B 새이름"),
    }
    files = {}
    for kind, kind_rows in rows.items():
        kind_rows = _new_month(kind_rows)
        if kind in failing:
            kind_rows[1][STATUS] = "직권말소"
            surge_rows = [r for r in kind_rows if r[CLOSED_ON] == SURGE_DAY]
            for day, surge_row in enumerate(surge_rows, start=1):
                surge_row[CLOSED_ON] = f"2020-04-{day:02d}"
        files[kind] = write_csv(folder / f"{kind}.csv", kind_rows, columns=COLUMNS)
    return files


def run(url: str, work: Callable[[AsyncEngine], Any]) -> Any:
    return with_engine(url, work)


def ingest(url: str, files: dict[str, Path]) -> dict[str, int]:
    ids = {}
    for kind, path in files.items():

        async def work(engine: AsyncEngine, kind: str = kind, path: Path = path) -> int:
            return (await ingest_file(engine, kind, path, kinds=KINDS)).snapshot_id

        ids[kind] = int(run(url, work))
    return ids


def normalize(url: str, unchanged: tuple[str, ...] = (), **options: bool) -> NormalizeResult:
    result: NormalizeResult = run(
        url, lambda engine: run_normalize(engine, unchanged=unchanged, kinds=KINDS, **options)
    )
    return result


def statuses(url: str) -> dict[int, str]:
    return {int(i): str(s) for i, s in fetch_all(url, "SELECT id, status FROM data_snapshot")}


def records(url: str, kinds: tuple[str, ...]) -> list[tuple[Any, ...]]:
    listed = ", ".join(f"'{kind}'" for kind in kinds)
    return [
        tuple(r)
        for r in fetch_all(
            url, f"SELECT * FROM license_record WHERE license_type IN ({listed}) ORDER BY id"
        )
    ]


def surge(url: str, group: str) -> list[tuple[Any, ...]]:
    return [
        tuple(r)
        for r in fetch_all(
            url,
            "SELECT jurisdiction_code, closed_on, closure_count, median_daily "
            "FROM closure_surge_day "
            f"WHERE count_group = '{group}' ORDER BY 1, 2",
        )
    ]


async def _as_of(engine: AsyncEngine) -> date | None:
    async with engine.connect() as conn:
        return await snapshot.current_as_of(conn)


@pytest.fixture
def db(clean_db: str) -> str:  # noqa: F811
    """`clean_db` + DB 업종 등록표에 가상 예시 종류(동기화 — 운영의 `jobs.sync_license_kinds`)."""
    run(clean_db, lambda engine: sync_kinds(engine, KINDS))
    return clean_db


def applied_month_a(url: str, tmp_path: Path) -> dict[str, int]:
    ids = ingest(url, month_a(tmp_path))
    result = normalize(url)
    assert result.applied and not result.held_back
    assert all(status == "validated" for status in statuses(url).values())
    # 시험의 전제: 셈 묶음 display_only의 급증일은 두 가상 종류를 합쳐야 생긴다(20 + 10건)
    assert [(code, str(day), count) for code, day, count, _ in surge(url, DISPLAY_ONLY)] == [
        ("3130000", "2020-03-09", 30)
    ]
    return ids


FOOD = ("general_restaurant", "rest_restaurant", "bakery")


def test_display_kind_failure_applies_food3_and_keeps_that_kind(db: str, tmp_path: Path) -> None:
    a = applied_month_a(db, tmp_path)
    shop_before = records(db, ("virtual_shop",))
    display_surge_before = surge(db, DISPLAY_ONLY)

    b = ingest(db, month_b(tmp_path, failing=("virtual_shop",)))
    result = normalize(db)

    # 반영했다 — 실패한 표시 전용 종류만 지난 반영 스냅샷(앞 달)으로 두었다
    assert result.applied
    assert result.held_back == (HeldBack("virtual_shop", b["virtual_shop"], a["virtual_shop"]),)
    assert {s.license_type: s.status for s in result.snapshots} == {
        "general_restaurant": "validated",
        "rest_restaurant": "validated",
        "virtual_shop": "failed",
        "virtual_shop2": "validated",
    }
    now = statuses(db)
    assert now[b["virtual_shop"]] == "failed" and now[a["virtual_shop"]] == "validated"
    assert all(now[b[kind]] == "validated" for kind in b if kind != "virtual_shop")

    # 식품 3종은 새 달 값
    changed = fetch_all(
        db,
        "SELECT status, closed_on::text, last_snapshot_id FROM license_record "
        "WHERE license_type = 'general_restaurant' AND mgmt_no = '3040000-101-2020-00001'",
    )[0]
    assert tuple(changed) == ("closed", "2026-09-30", b["general_restaurant"])
    rest = fetch_all(
        db,
        "SELECT DISTINCT last_snapshot_id FROM license_record "
        "WHERE license_type = 'rest_restaurant'",
    )
    assert [r[0] for r in rest] == [b["rest_restaurant"]]

    # 실패한 종류의 기록은 그대로(모든 열), 같은 셈 묶음의 다른 표시 전용 종류는 새 달 값
    assert records(db, ("virtual_shop",)) == shop_before
    shop2 = fetch_all(
        db,
        "SELECT name, last_snapshot_id, bulk_closure FROM license_record "
        "WHERE license_type = 'virtual_shop2' ORDER BY mgmt_no",
    )
    assert (shop2[0].name, shop2[0].last_snapshot_id) == ("가상예시B 새이름", b["virtual_shop2"])
    # 급증일은 실패한 종류의 지난 반영 기록과 함께 센다 — 빼고 세면 10건이라 급증일이 아니다
    assert surge(db, DISPLAY_ONLY) == display_surge_before
    assert all(r.bulk_closure for r in shop2[1:])

    # 검증 기록: 실패한 스냅샷은 DV5·반영 안 됨, 반영한 스냅샷에도 무엇을 지난 값으로 두었는지
    validation = dict(fetch_all(db, "SELECT id, validation->'normalize' FROM data_snapshot"))
    held = [
        {
            "license_type": "virtual_shop",
            "failed_snapshot_id": b["virtual_shop"],
            "kept_snapshot_id": a["virtual_shop"],
        }
    ]
    failed = validation[b["virtual_shop"]]
    assert failed["failed"] == ["DV5"] and not failed["applied"] and failed["held_back"] == held
    for kind in ("general_restaurant", "virtual_shop2"):
        assert validation[b[kind]]["applied"] and validation[b[kind]]["held_back"] == held
    # DV9(셈 묶음의 급증일 수)는 반영한 입력으로 센 값이다 — 실패한 파일로 세면 0
    assert validation[b["virtual_shop2"]]["checks"]["DV9"]["surge_cells"] == 1
    assert failed["checks"]["DV9"]["surge_cells"] == 0

    # 화면 기준일은 기준율 그룹(식품 3종)의 새 달 — 앞 달에 남은 표시 전용 종류가 당기지 않는다
    assert run(db, _as_of) == date(2026, 12, 2)


def test_food3_result_is_the_same_as_without_the_failing_kind(db: str, tmp_path: Path) -> None:
    """식품 3종 값은 표시 전용 종류의 실패와 상관없이 같다 — 표시 전용 종류가 모두 통과한 달과
    견준다(`license_record` 식품 3종 모든 열(id 제외)·식품 3종 급증일)."""
    applied_month_a(db, tmp_path)
    ingest(db, month_b(tmp_path, failing=("virtual_shop",)))
    assert normalize(db).held_back
    columns = (
        "license_type, mgmt_no, name, status, opened_on, closed_on, pnu, floor, ho_list, "
        "bulk_closure, source_updated_at, parse_version"
    )
    held = fetch_all(
        db,
        f"SELECT {columns} FROM license_record WHERE license_type IN "
        "('general_restaurant', 'rest_restaurant') ORDER BY 1, 2",
    )
    held_surge = surge(db, FOOD3)

    # 같은 DB를 비우고 표시 전용 종류가 모두 통과하는 새 달로 다시 한다
    execute(db, "TRUNCATE license_record, closure_surge_day, data_snapshot CASCADE")
    applied_month_a(db, tmp_path / "again")
    ingest(db, month_b(tmp_path, name="b-pass"))
    passing = normalize(db)
    assert passing.applied and not passing.held_back
    assert [
        tuple(r)
        for r in fetch_all(
            db,
            f"SELECT {columns} FROM license_record WHERE license_type IN "
            "('general_restaurant', 'rest_restaurant') ORDER BY 1, 2",
        )
    ] == [tuple(r) for r in held]
    assert surge(db, FOOD3) == held_surge


def test_base_rate_kind_failure_still_stops_everything(db: str, tmp_path: Path) -> None:
    """기준율 그룹 종류가 실패하면 표시 전용 종류가 함께 실패했든 아니든 아무것도 반영하지
    않는다(T-140 전과 같다)."""
    a = applied_month_a(db, tmp_path)
    everything = records(db, (*FOOD, "virtual_shop", "virtual_shop2"))
    surge_before = fetch_all(db, "SELECT * FROM closure_surge_day ORDER BY 1, 2, 3")

    b = ingest(db, month_b(tmp_path, failing=("general_restaurant", "virtual_shop")))
    result = normalize(db)

    assert not result.applied and not result.held_back
    assert (result.records, result.surge_days) == (0, 0)
    assert {s.license_type: s.status for s in result.snapshots} == {
        "general_restaurant": "failed",
        "rest_restaurant": "unchanged",
        "virtual_shop": "failed",
        "virtual_shop2": "unchanged",
    }
    now = statuses(db)
    assert (now[b["general_restaurant"]], now[b["virtual_shop"]]) == ("failed", "failed")
    assert (now[b["rest_restaurant"]], now[b["virtual_shop2"]]) == ("loaded", "loaded")
    assert all(now[a[kind]] == "validated" for kind in a)
    assert records(db, (*FOOD, "virtual_shop", "virtual_shop2")) == everything
    assert fetch_all(db, "SELECT * FROM closure_surge_day ORDER BY 1, 2, 3") == surge_before
    assert run(db, _as_of) == date(2026, 10, 7)  # 앞 달 그대로


def test_retry_of_the_held_back_kind_alone_is_applied(db: str, tmp_path: Path) -> None:
    """실패한 표시 전용 종류의 파일을 다시 받아 그 종류만 적재하면 `--unchanged` 없이 반영된다
    (섞임 검사 — 새로 적재된 종류가 모두 표시 전용). 식품 3종 기록은 그대로다."""
    applied_month_a(db, tmp_path)
    ingest(db, month_b(tmp_path, failing=("virtual_shop",)))
    assert normalize(db).held_back
    food_before = records(db, FOOD)

    fixed = month_b(tmp_path, name="b-fixed")["virtual_shop"]
    retry = ingest(db, {"virtual_shop": fixed})["virtual_shop"]
    result = normalize(db)

    assert result.applied and not result.held_back
    assert statuses(db)[retry] == "validated"
    shop = fetch_all(
        db,
        "SELECT name, last_snapshot_id FROM license_record "
        "WHERE license_type = 'virtual_shop' ORDER BY mgmt_no LIMIT 1",
    )[0]
    assert tuple(shop) == ("가상예시A 새이름", retry)
    assert records(db, FOOD) == food_before


def test_new_food_files_with_a_display_file_missing_are_still_refused(
    db: str, tmp_path: Path
) -> None:
    """식품 파일만 적재하고 표시 전용 파일을 빠뜨리면 지금처럼 멈춘다. 포털이 그 종류를 갱신하지
    않아 `--unchanged`로 지정하면 진행하고, 화면 기준일은 식품 3종의 새 달이다(앞 달로 당겨지지
    않는다 — T-140 전에는 지정한 종류의 앞 기준일)."""
    applied_month_a(db, tmp_path)
    files = month_b(tmp_path)
    ingest(db, {kind: files[kind] for kind in ("general_restaurant", "rest_restaurant")})

    with pytest.raises(NormalizeError, match="virtual_shop"):
        normalize(db)
    result = normalize(db, unchanged=("virtual_shop", "virtual_shop2"))
    assert result.applied and not result.held_back
    assert run(db, _as_of) == date(2026, 12, 2)


def test_strict_mode_for_rollback_keeps_all_or_nothing(db: str, tmp_path: Path) -> None:
    """되돌리기가 쓰는 `hold_back_display_only=False`는 T-140 전과 같다 — 표시 전용 종류만 실패해도
    아무것도 반영하지 않는다."""
    applied_month_a(db, tmp_path)
    everything = records(db, (*FOOD, "virtual_shop", "virtual_shop2"))
    b = ingest(db, month_b(tmp_path, failing=("virtual_shop",)))

    result = normalize(db, hold_back_display_only=False)

    assert not result.applied and not result.held_back
    now = statuses(db)
    assert now[b["virtual_shop"]] == "failed"
    assert all(now[b[kind]] == "loaded" for kind in b if kind != "virtual_shop")
    assert records(db, (*FOOD, "virtual_shop", "virtual_shop2")) == everything
