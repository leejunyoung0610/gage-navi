"""정규화 잡의 섞임 검사와 실행 결과 (T-114, T-140). 종류 코드는 모두 가상 예시다.

- 섞임 검사(`check_mixed`): 새로 적재된 종류가 모두 표시 전용이면 섞여도 진행한다(T-140).
  기준율 그룹 종류가 새로 적재됐는데 새 파일이 없는 종류가 있으면 표시 전용이어도 지금처럼 멈춘다
- 잡 종료 코드: 표시 전용 종류를 지난 값으로 둔 반영은 2(docs/runbooks/monthly-refresh.md 2단계)
"""

import json

import pytest

from app.location.normalize.job import (
    HeldBack,
    NormalizeError,
    NormalizeResult,
    SnapshotResult,
    check_mixed,
)
from jobs import normalize_licenses

DISPLAY = frozenset({"virtual_shop", "virtual_shop2"})


def test_only_display_kinds_newly_loaded_is_not_mixed() -> None:
    """실패해 지난 값으로 둔 표시 전용 종류의 파일을 다시 받아 그 종류만 반영하거나, 새 종류를
    더할 때."""
    statuses = {"virtual_food": "validated", "virtual_shop": "loaded", "virtual_shop2": "validated"}
    check_mixed(statuses, (), DISPLAY)


def test_display_exception_is_off_without_display_kinds() -> None:
    """되돌리기(`hold_back_display_only=False`)는 표시 전용 예외 없이 T-140 전과 같다."""
    statuses = {"virtual_food": "validated", "virtual_shop": "loaded"}
    with pytest.raises(NormalizeError, match="virtual_food"):
        check_mixed(statuses, ())


def test_new_base_rate_file_with_a_display_kind_left_behind_is_mixed() -> None:
    """식품 파일만 적재하고 표시 전용 파일을 빠뜨리면 지금처럼 멈춘다 — 표시 전용 종류가 말없이
    앞 달로 남지 않게."""
    statuses = {"virtual_food": "loaded", "virtual_shop": "validated", "virtual_shop2": "loaded"}
    with pytest.raises(NormalizeError, match="virtual_shop"):
        check_mixed(statuses, (), DISPLAY)
    # 포털이 그 종류를 갱신하지 않은 것을 확인하고 지정하면 진행한다(T-114 그대로)
    check_mixed(statuses, ("virtual_shop",), DISPLAY)


def test_display_and_base_rate_kinds_newly_loaded_mixed_with_an_old_one_is_mixed() -> None:
    statuses = {"virtual_food": "loaded", "virtual_food2": "validated", "virtual_shop": "loaded"}
    with pytest.raises(NormalizeError, match="virtual_food2"):
        check_mixed(statuses, (), DISPLAY)


def test_all_new_or_all_applied_is_not_mixed() -> None:
    check_mixed({"virtual_food": "loaded", "virtual_shop": "loaded"}, (), DISPLAY)
    check_mixed({"virtual_food": "validated", "virtual_shop": "validated"}, (), DISPLAY)


def _result(held_back: tuple[HeldBack, ...], applied: bool = True) -> NormalizeResult:
    validation = {
        "failed": [],
        "warnings": [],
        "records": 1,
        "non_seoul_excluded": 0,
        "no_fixed_place": 0,
        "floor_conflict": 0,
        "ho_conflict": 0,
    }
    return NormalizeResult(
        applied=applied,
        snapshots=(SnapshotResult(4, "virtual_food", "validated", validation),),
        records=1,
        surge_days=0,
        held_back=held_back,
    )


@pytest.mark.parametrize(
    ("result", "code"),
    [
        (_result(()), 0),
        (_result((HeldBack("virtual_shop", 5, 2),)), 2),
        (_result((), applied=False), 1),
    ],
)
def test_exit_code_tells_held_back_kinds_apart(
    result: NormalizeResult,
    code: int,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    async def run(unchanged: tuple[str, ...] = ()) -> NormalizeResult:
        return result

    monkeypatch.setattr(normalize_licenses, "run", run)
    assert normalize_licenses.main([]) == code
    printed = json.loads(capsys.readouterr().out)
    assert printed["applied"] == result.applied
    assert printed["held_back"] == [held.as_json() for held in result.held_back]
