"""업종(인허가 종류) 등록표 검증 (T-130, ADR-033).

`VALID`와 그 변형은 테스트용 가상 예시다(종류 `virtual_*`·데이터셋 번호 `99999999`는 실제가 아니다).
"""

import re

import pytest

from app.location.kinds import (
    FOOD3,
    REGISTRY_PATH,
    LicenseKind,
    RegistryError,
    StatsScopeError,
    ensure_stats_scope,
    parse_registry,
    registry,
)
from app.location.stats.card import LICENSE_TYPES, LicenseTypeOut
from tests.license_kinds_seed import SEED_0011

FOOD3_KINDS = ("general_restaurant", "rest_restaurant", "bakery")

VALID = """
[[group]]
code = "food"
name = "가상 예시 묶음"

[[kind]]
code = "virtual_food"
name = "가상 예시 음식점"
dataset = "99999999"
group = "food"
base_rate_group = "food3"
no_fixed_place_categories = ["푸드트럭"]
active = true

[[kind]]
code = "virtual_shop"
name = "가상 예시 상점"
dataset = "99999998"
group = "food"
active = false
"""


def _replace(old: str, new: str, *, count: int = 1) -> str:
    assert VALID.count(old) >= count
    return VALID.replace(old, new, count)


# --- 저장소 등록표 -----------------------------------------------------------------------------


def test_food3_kinds_keep_their_values() -> None:
    """T-130은 구조만 바꾼다: 식품 3종의 이름·업태 규칙·순서는 상수였던 값 그대로다.

    등록표에 새 종류를 더해도(T-131·T-111) 이 테스트는 그대로 통과해야 한다.
    """
    current = registry()
    assert current.members(FOOD3) == FOOD3_KINDS
    assert set(FOOD3_KINDS) <= set(current.active_codes())
    assert [current.label(code) for code in FOOD3_KINDS] == [
        "일반음식점",
        "휴게음식점",
        "제과점영업",
    ]
    fixed = current.no_fixed_place()
    assert {code: fixed[code] for code in FOOD3_KINDS} == {
        code: frozenset({"푸드트럭", "이동조리"}) for code in FOOD3_KINDS
    }


def test_card_license_types_match_the_response_model() -> None:
    """기준율 카드의 종류별 결과(`LicenseTypeOut`, 사전 등록)는 등록표 food3 구성원과 같다."""
    assert LICENSE_TYPES == registry().members(FOOD3)
    assert tuple(LicenseTypeOut.model_fields) == LICENSE_TYPES


def test_migration_seed_is_fixed_and_registered() -> None:
    """0011의 행은 고정값이고, 모두 등록표의 food3 구성원이다(동기화가 지울 일이 없다)."""
    source = (REGISTRY_PATH.parents[2] / "alembic/versions/0011_license_kind.py").read_text("utf-8")
    seeded = re.findall(
        r"\('([a-z_]+)', '([^']+)', '([a-z]+)', '([a-z0-9]+)', '([0-9]+)', true\)", source
    )
    assert seeded == SEED_0011
    assert tuple(code for code, *_ in SEED_0011) == registry().members(FOOD3)


# --- 검증 -------------------------------------------------------------------------------------


def test_valid_registry_parses() -> None:
    parsed = parse_registry(VALID)
    assert parsed.codes() == ("virtual_food", "virtual_shop")
    assert parsed.active_codes() == ("virtual_food",)
    assert parsed.members(FOOD3) == ("virtual_food",)
    assert parsed.get("virtual_shop") == LicenseKind(
        code="virtual_shop",
        name="가상 예시 상점",
        dataset="99999998",
        group="food",
        base_rate_group=None,
        no_fixed_place_categories=frozenset(),
        active=False,
    )
    with pytest.raises(RegistryError, match="등록표에 없는"):
        parsed.get("pub")


@pytest.mark.parametrize(
    ("text", "message"),
    [
        # 코드 중복
        (_replace('code = "virtual_shop"', 'code = "virtual_food"'), "종류 코드가 두 번"),
        (VALID + '\n[[group]]\ncode = "food"\nname = "가상"\n', "그룹 코드가 두 번"),
        # 필수 값
        (_replace('dataset = "99999998"\n', ""), "빠진 키 dataset"),
        (_replace("active = false\n", ""), "빠진 키 active"),
        (_replace('name = "가상 예시 묶음"\n', ""), r"group\[0\]: 빠진 키 name"),
        (_replace('name = "가상 예시 상점"', 'name = "  "'), r"kind\[1\]\.name: 비어 있지 않은"),
        # 알 수 없는 키
        (_replace("active = false", 'active = false\nlabel = "가상"'), "모르는 키 label"),
        (
            _replace('name = "가상 예시 묶음"', 'name = "가상 예시 묶음"\ncolor = "red"'),
            "모르는 키 color",
        ),
        ('region = "11"\n' + VALID, "등록표: 모르는 키 region"),
        # 값 형식
        (_replace('code = "virtual_shop"', 'code = "Virtual-Shop"'), "영문 소문자"),
        (_replace('dataset = "99999998"', 'dataset = "15045016a"'), "데이터셋 번호"),
        (_replace('dataset = "99999998"', "dataset = 99999998"), "비어 있지 않은 글자"),
        (_replace('code = "virtual_shop"', 'code = "virtual_shop\\n"'), "영문 소문자"),
        (_replace('dataset = "99999998"', 'dataset = "99999998\\n"'), "데이터셋 번호"),
        (_replace("active = false", 'active = "false"'), "true 또는 false"),
        (_replace('group = "food"\nactive', 'group = "retail"\nactive'), "없는 그룹"),
        (_replace('["푸드트럭"]', '"푸드트럭"'), "글자 목록"),
        (_replace('["푸드트럭"]', '["푸드트럭", ""]'), "글자 목록"),
        # 기준율 그룹 구성: 사전 등록한 그룹만
        (_replace('base_rate_group = "food3"', 'base_rate_group = "retail"'), "사전 등록하지 않은"),
        (_replace('base_rate_group = "food3"', 'base_rate_group = ""'), "비어 있지 않은"),
        # 빈 등록표
        ('[[group]]\ncode = "food"\nname = "가상"\n', r"\[\[kind\]\]가 하나 이상"),
        ("", r"\[\[group\]\]이 하나 이상"),
        ("[[kind", "TOML 형식 오류"),
    ],
    ids=[
        "duplicate-kind",
        "duplicate-group",
        "missing-dataset",
        "missing-active",
        "group-missing-name",
        "blank-name",
        "unknown-kind-key",
        "unknown-group-key",
        "unknown-top-key",
        "bad-code",
        "bad-dataset",
        "dataset-not-string",
        "code-trailing-newline",
        "dataset-trailing-newline",
        "active-not-bool",
        "unknown-group",
        "categories-not-list",
        "blank-category",
        "unregistered-base-rate-group",
        "blank-base-rate-group",
        "no-kinds",
        "empty-file",
        "bad-toml",
    ],
)
def test_invalid_registry_is_rejected(text: str, message: str) -> None:
    with pytest.raises(RegistryError, match=message):
        parse_registry(text)


# --- 통계 범위 가드 ----------------------------------------------------------------------------


def test_stats_scope_passes_for_food3_only() -> None:
    ensure_stats_scope(FOOD3_KINDS)
    ensure_stats_scope([])
    ensure_stats_scope(["virtual_food"], parse_registry(VALID))


@pytest.mark.parametrize("codes", [["virtual_food", "virtual_shop"], ["virtual_food", "unlisted"]])
def test_stats_scope_stops_outside_food3(codes: list[str]) -> None:
    """기준율 그룹이 없거나 등록표에 없는 종류가 섞이면 이력·통계를 계산하지 않는다(ADR-033)."""
    with pytest.raises(StatsScopeError, match=codes[1]):
        ensure_stats_scope(codes, parse_registry(VALID))
