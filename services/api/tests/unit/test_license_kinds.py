"""업종(인허가 종류) 등록표 검증 (T-130, ADR-033).

`VALID`와 그 변형은 테스트용 가상 예시다(종류 `virtual_*`·데이터셋 번호 `99999999`는 실제가 아니다).
"""

import re

import pytest

from app.location.kind_out import (
    KindGroupOut,
    LicenseKindOut,
    base_rate_kinds_out,
    license_kinds_out,
    registry_ordered,
)
from app.location.kinds import (
    DISPLAY_ONLY,
    FOOD3,
    GROUP_SHAPES,
    REGISTERED_BASE_RATE_GROUPS,
    REGISTRY_PATH,
    FloorColumns,
    KindGroup,
    LicenseKind,
    RegistryError,
    base_rate_kinds,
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
shape = "circle"

[[kind]]
code = "virtual_food"
name = "가상 예시 음식점"
label = "가상 예시 식당"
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
    assert [current.get(code).name for code in FOOD3_KINDS] == [
        "일반음식점",
        "휴게음식점",
        "제과점영업",
    ]
    fixed = current.no_fixed_place()
    assert {code: fixed[code] for code in FOOD3_KINDS} == {
        code: frozenset({"푸드트럭", "이동조리"}) for code in FOOD3_KINDS
    }


def test_food3_screen_labels_keep_the_t132_copy() -> None:
    """화면 이름(`label`)은 T-132 전 웹 상수의 문구 그대로다 — 제과점영업만 "제과점"(타임라인).

    웹은 이 값을 응답 `license_kind.label`로 받아 그린다(docs/30 §2). 이름을 바꾸면 화면 문구가
    바뀐다.
    """
    current = registry()
    assert [current.label(code) for code in FOOD3_KINDS] == ["일반음식점", "휴게음식점", "제과점"]
    assert [current.group(current.get(code).group).code for code in FOOD3_KINDS] == ["food"] * 3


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
    assert parsed.group("food") == KindGroup(code="food", name="가상 예시 묶음", shape="circle")
    assert parsed.get("virtual_food").label == parsed.label("virtual_food") == "가상 예시 식당"
    assert parsed.get("virtual_food").name == "가상 예시 음식점"
    # label이 없으면 화면 이름 = 원천 이름
    assert parsed.get("virtual_shop") == LicenseKind(
        code="virtual_shop",
        name="가상 예시 상점",
        label="가상 예시 상점",
        dataset="99999998",
        group="food",
        base_rate_group=None,
        no_fixed_place_categories=frozenset(),
        active=False,
    )
    with pytest.raises(RegistryError, match="등록표에 없는"):
        parsed.get("pub")
    with pytest.raises(RegistryError, match="등록표에 없는 업종 그룹"):
        parsed.group("retail")


@pytest.mark.parametrize(
    ("text", "message"),
    [
        # 코드 중복
        (_replace('code = "virtual_shop"', 'code = "virtual_food"'), "종류 코드가 두 번"),
        (
            VALID + '\n[[group]]\ncode = "food"\nname = "가상"\nshape = "star"\n',
            "그룹 코드가 두 번",
        ),
        # 그룹 모양(T-111): 필수, 정한 모양 중 하나, 그룹끼리 겹치지 않는다
        (_replace('shape = "circle"\n', ""), r"group\[0\]: 빠진 키 shape"),
        (_replace('shape = "circle"', 'shape = "heart"'), r"group\[0\]\.shape: circle, triangle"),
        (_replace('shape = "circle"', 'shape = ""'), r"group\[0\]\.shape: 비어 있지 않은"),
        (
            VALID + '\n[[group]]\ncode = "shop"\nname = "가상"\nshape = "circle"\n',
            "그룹 모양 코드가 두 번",
        ),
        # 필수 값
        (_replace('dataset = "99999998"\n', ""), "빠진 키 dataset"),
        (_replace("active = false\n", ""), "빠진 키 active"),
        (_replace('name = "가상 예시 묶음"\n', ""), r"group\[0\]: 빠진 키 name"),
        (_replace('name = "가상 예시 상점"', 'name = "  "'), r"kind\[1\]\.name: 비어 있지 않은"),
        # 화면 이름(label, T-132): 선택 키지만 쓰면 비어 있지 않은 글자
        (_replace('label = "가상 예시 식당"', 'label = ""'), r"kind\[0\]\.label: 비어 있지 않은"),
        (_replace('label = "가상 예시 식당"', 'label = "  "'), r"kind\[0\]\.label: 비어 있지 않은"),
        (_replace('label = "가상 예시 식당"', "label = 3"), r"kind\[0\]\.label: 비어 있지 않은"),
        # 알 수 없는 키
        (_replace("active = false", 'active = false\nicon = "가상"'), "모르는 키 icon"),
        (_replace('label = "가상 예시 식당"', 'labels = "가상"'), "모르는 키 labels"),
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
        "group-missing-shape",
        "group-unknown-shape",
        "group-blank-shape",
        "duplicate-group-shape",
        "missing-dataset",
        "missing-active",
        "group-missing-name",
        "blank-name",
        "empty-label",
        "blank-label",
        "label-not-string",
        "unknown-kind-key",
        "misspelled-label",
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


# --- 원천 파일 형식 키 (T-131) ------------------------------------------------------------------

# 가상 예시 종류에 붙이는 형식 키. 컬럼 이름은 실제 원천 파일의 이름이다(docs/03 D1.1)
FORMAT = """
columns = { "소재지면적" = "약국영업면적" }
absent_columns = ["업태구분명"]
floor_columns = { ground = "사용시작지상층", basement = "사용시작지하층" }
"""


def _with_format(keys: str = FORMAT) -> str:
    return _replace('group = "food"\nactive = false', 'group = "food"\nactive = false' + keys)


def test_format_keys_parse() -> None:
    shop = parse_registry(_with_format()).get("virtual_shop")
    assert shop.columns == (("소재지면적", "약국영업면적"),)
    assert shop.absent_columns == frozenset({"업태구분명"})
    assert shop.floor_columns == FloorColumns(ground="사용시작지상층", basement="사용시작지하층")
    # 이름을 바꾼 컬럼, 파일에 없는 컬럼, 적지 않은 컬럼(식품 3종과 같은 이름)
    assert shop.source_column("소재지면적") == "약국영업면적"
    assert shop.source_column("업태구분명") is None
    assert shop.source_column("관리번호") == "관리번호"
    # 형식 키를 쓰지 않은 종류는 식품 3종 파일 형식 그대로
    food = parse_registry(VALID).get("virtual_food")
    assert (food.columns, food.absent_columns, food.floor_columns) == ((), frozenset(), None)


def test_unverified_dataset_is_left_empty_only_while_inactive() -> None:
    """확인하지 않은 데이터셋 번호는 지어내지 않고 ""로 둔다(AGENTS.md §2.3).

    적재할 종류(active)는 번호가 있어야 한다.
    """
    parsed = parse_registry(_replace('dataset = "99999998"', 'dataset = ""'))
    assert parsed.get("virtual_shop").dataset is None
    with pytest.raises(RegistryError, match=r"kind\[0\]\.dataset: 비어 있지 않은"):
        parse_registry(_replace('dataset = "99999999"', 'dataset = ""'))


@pytest.mark.parametrize(
    ("keys", "message"),
    [
        ('columns = "약국영업면적"', "columns: 표여야"),
        (
            'columns = { "사용시작지상층" = "층" }',
            "이름을 바꿀 수 없는 컬럼이에요 \\(사용시작지상층\\)",
        ),
        ('columns = { "소재지면적" = "" }', r"columns\.소재지면적: 비어 있지 않은"),
        ('columns = { "소재지면적" = "소재지면적" }', "이름이 같으면 적지 않아요"),
        ('columns = { "소재지면적" = "총면적", "업태구분명" = "총면적" }', "두 번 읽을 수 없어요"),
        ('absent_columns = "업태구분명"', "absent_columns: 글자 목록"),
        ('absent_columns = ["관리번호"]', "빠지면 기록을 만들 수 없는 컬럼이에요 \\(관리번호\\)"),
        ('absent_columns = ["지번주소"]', "빠지면 기록을 만들 수 없는"),
        ('absent_columns = ["업태구분명", "업태구분명"]', "같은 컬럼이 두 번"),
        (
            'columns = { "업태구분명" = "위생업태명" }\nabsent_columns = ["업태구분명"]',
            "함께 있어요 \\(업태구분명\\)",
        ),
        ('floor_columns = "사용시작지상층"', "floor_columns: 표여야"),
        ('floor_columns = { ground = "사용시작지상층" }', "floor_columns: 빠진 키 basement"),
        ('floor_columns = { ground = "가", basement = "나", top = "다" }', "모르는 키 top"),
        ('floor_columns = { ground = "층", basement = "층" }', "같은 컬럼이에요"),
        ('floor_columns = { ground = "", basement = "층" }', r"floor_columns\.ground: 비어 있지"),
    ],
    ids=[
        "columns-not-table",
        "columns-unknown-internal",
        "columns-empty-source",
        "columns-same-name",
        "columns-shared-source",
        "absent-not-list",
        "absent-required-mgmt-no",
        "absent-required-address",
        "absent-duplicate",
        "renamed-and-absent",
        "floor-not-table",
        "floor-missing-key",
        "floor-unknown-key",
        "floor-same-column",
        "floor-empty",
    ],
)
def test_invalid_format_keys_are_rejected(keys: str, message: str) -> None:
    with pytest.raises(RegistryError, match=message):
        parse_registry(_with_format("\n" + keys))


@pytest.mark.parametrize(
    "column",
    ["개방자치단체코드", "관리번호", "영업상태명", "지번주소", "도로명주소", "데이터갱신시점"],
)
def test_columns_read_by_fixed_name_cannot_be_renamed(column: str) -> None:
    """적재·실측·픽스처 잡이 원천 행을 내부 이름 그대로 읽는 컬럼은 이름을 바꿀 수 없다 (T-139).

    `지번주소`를 바꾸면 등록표 검증은 통과하고 `iter_rows`의 필수 컬럼 검사에서 멈췄고,
    `개방자치단체코드`를 바꾸면 적재 수(`has_seoul_address`)가 관할 코드 없이 옛 표기를 판정했다.
    """
    keys = f'\ncolumns = {{ "{column}" = "가상예시컬럼" }}'
    with pytest.raises(RegistryError, match=rf"이름을 바꿀 수 없어요 \({column}\)"):
        parse_registry(_with_format(keys))


@pytest.mark.parametrize(
    ("keys", "shared"),
    [
        # 이름을 바꾼 컬럼이 이름을 바꾸지 않은 다른 내부 컬럼과 같은 파일 컬럼을 읽는다
        ('columns = { "소재지면적" = "사업장명" }', "사업장명 ← 소재지면적, 사업장명"),
        # 선택 컬럼(인허가취소일자)도 파일에 있으면 읽는다
        (
            'columns = { "소재지면적" = "인허가취소일자" }',
            "인허가취소일자 ← 소재지면적, 인허가취소일자",
        ),
        # 원천 층 컬럼이 내부 컬럼과 같은 파일 컬럼
        (
            'floor_columns = { ground = "사업장명", basement = "사용시작지하층" }',
            "사업장명 ← 사업장명, floor_columns.ground",
        ),
        (
            'columns = { "소재지면적" = "층" }\n'
            'floor_columns = { ground = "사용시작지상층", basement = "층" }',
            "층 ← 소재지면적, floor_columns.basement",
        ),
    ],
    ids=["renamed-vs-unrenamed", "renamed-vs-optional", "floor-vs-unrenamed", "floor-vs-renamed"],
)
def test_one_source_column_cannot_be_read_twice(keys: str, shared: str) -> None:
    """파일 컬럼 하나를 내부 컬럼 둘로 읽지 않는다(T-139). 예전에는 이름을 바꾼 컬럼끼리만 봤다."""
    with pytest.raises(RegistryError, match=f"두 번 읽을 수 없어요: {re.escape(shared)}"):
        parse_registry(_with_format("\n" + keys))


def test_absent_or_renamed_away_columns_free_their_source_name() -> None:
    """파일에 없다고 적었거나 다른 이름으로 읽는 내부 컬럼의 이름은 다른 컬럼이 써도 된다."""
    reused = parse_registry(
        _with_format('\ncolumns = { "소재지면적" = "업태구분명" }\nabsent_columns = ["업태구분명"]')
    ).get("virtual_shop")
    assert reused.source_column("소재지면적") == "업태구분명"
    assert reused.source_column("업태구분명") is None
    swapped = parse_registry(
        _with_format('\ncolumns = { "소재지면적" = "업태구분명", "업태구분명" = "소재지면적" }')
    ).get("virtual_shop")
    assert dict(swapped.columns) == {"소재지면적": "업태구분명", "업태구분명": "소재지면적"}


def test_candidate_kinds_are_display_only() -> None:
    """T-110 후보 6종(2026-12-06 사용자 결정)은 기준율 그룹이 없다 — 표시 전용(ADR-033 개정).

    T-111(2026-12-07 사용자 결정): 미용업·이용업·노래연습장업·PC방을 적재한다. 노래연습장업은
    데이터셋 번호를 확인하기 전이라 아직 닫혀 있다(번호 없이는 `active = true`가 될 수 없다).
    약국·안경업은 DV6 실패로 닫아 둔다.
    """
    current = registry()
    others = [kind for kind in current.kinds if kind.code not in FOOD3_KINDS]
    assert {kind.name for kind in others} == {
        "미용업",
        "이용업",
        "약국",
        "안경업",
        "노래연습장업",
        "인터넷컴퓨터게임시설제공업",
    }
    assert all(kind.base_rate_group is None for kind in others)
    assert {current.get(code).name for code in current.active_codes()} - set(
        current.get(code).name for code in FOOD3_KINDS
    ) == {"미용업", "이용업", "인터넷컴퓨터게임시설제공업"}
    # 원천 층 컬럼은 미용업·이용업만 (docs/10 §3.1, 2026-12-06 사용자 결정)
    assert sorted(kind.name for kind in current.kinds if kind.floor_columns) == ["미용업", "이용업"]
    # 노래연습장업 데이터셋 번호는 확인 전이라 비어 있다 (TODO(🔎 T-131))
    assert [kind.name for kind in current.kinds if kind.dataset is None] == ["노래연습장업"]
    # 관리번호에 관할 코드를 붙이는 종류 (docs/03 D1.1, 2026-12-06 사용자 결정)
    assert sorted(kind.name for kind in current.kinds if kind.mgmt_no_with_jurisdiction) == [
        "노래연습장업",
        "안경업",
        "인터넷컴퓨터게임시설제공업",
    ]


def test_group_shapes_are_distinct_and_known() -> None:
    """업종 그룹 모양 (T-111, docs/03 D1.1): 그룹마다 다른 모양, 웹 `GroupMark`가 그리는 이름.

    모양은 화면에서 그룹을 색이 아니라 글자·모양으로 가르는 값이다(docs/40 §13.3).
    """
    current = registry()
    shapes = [group.shape for group in current.groups]
    assert len(set(shapes)) == len(shapes)
    assert set(shapes) <= set(GROUP_SHAPES)
    assert {group.code: group.shape for group in current.groups} == {
        "food": "circle",
        "living": "triangle",
        "health": "square",
        "culture": "diamond",
    }
    # ▼는 폐업 처리 몰린 날 표시라 그룹 모양으로 쓰지 않는다
    assert "triangle_down" not in GROUP_SHAPES


def test_display_group_names_follow_the_user_decision() -> None:
    """업종 그룹 화면 이름 (2026-12-08 사용자 결정). 코드는 원천 분류 그대로."""
    current = registry()
    assert current.group(current.get("beauty").group).name == "미용·이용"
    assert current.group(current.get("barber").group).name == "미용·이용"
    assert current.group(current.get("karaoke").group).name == "노래방·PC방"
    assert current.group(current.get("pc_room").group).name == "노래방·PC방"


# --- 통계 범위 (ADR-033 개정, docs/10 §7.0) -----------------------------------------------------


def test_base_rate_kinds_come_from_the_registry_group() -> None:
    """통계에 쓰는 종류 = 기준율 그룹(food3) 종류.

    표시 전용·등록표에 없는 종류는 들어가지 않는다."""
    assert base_rate_kinds() == FOOD3_KINDS
    assert base_rate_kinds(parse_registry(VALID)) == ("virtual_food",)


def test_base_rate_kinds_out_is_the_registry_food3_members() -> None:
    """층 응답 `base_rate_kinds`(docs/30, T-111): 기준율 그룹 종류, 등록표 순서, 응답 모양."""
    kinds = base_rate_kinds_out()
    assert [kind.code for kind in kinds] == list(FOOD3_KINDS)
    assert [kind.label for kind in kinds] == ["일반음식점", "휴게음식점", "제과점"]
    assert {kind.group.name for kind in kinds} == {registry().group("food").name}
    assert [kind.code for kind in base_rate_kinds_out(parse_registry(VALID))] == ["virtual_food"]


def test_count_group_is_the_base_rate_group_or_display_only() -> None:
    """셈 묶음(docs/10 §5): 기준율 그룹, 없으면 display_only. 등록표에 없는 종류도 display_only."""
    parsed = parse_registry(VALID)
    assert parsed.count_group("virtual_food") == FOOD3
    assert parsed.count_group("virtual_shop") == DISPLAY_ONLY
    assert parsed.count_group("unlisted") == DISPLAY_ONLY
    assert parsed.count_groups(["virtual_food", "unlisted"]) == {
        "virtual_food": FOOD3,
        "unlisted": DISPLAY_ONLY,
    }
    assert DISPLAY_ONLY not in REGISTERED_BASE_RATE_GROUPS
    current = registry()
    assert {current.count_group(code) for code in FOOD3_KINDS} == {FOOD3}
    assert {current.count_group(code) for code in ("beauty", "pc_room", "karaoke")} == {
        DISPLAY_ONLY
    }


def test_record_key_adds_the_jurisdiction_only_when_registered() -> None:
    """내부 키 (docs/03 D1.1): `mgmt_no_with_jurisdiction`인 종류만 `{관할}-{관리번호}`."""
    keyed = parse_registry(
        _replace("active = false\n", "active = false\nmgmt_no_with_jurisdiction = true\n")
    ).get("virtual_shop")
    assert keyed.mgmt_no_with_jurisdiction
    assert keyed.record_key(" 3040000 ", "CDFF0001") == "3040000-CDFF0001"
    plain = parse_registry(VALID).get("virtual_food")
    assert plain.record_key("3040000", "3040000-101-2020-00001") == "3040000-101-2020-00001"
    with pytest.raises(RegistryError, match="mgmt_no_with_jurisdiction"):
        parse_registry(
            _replace("active = false\n", 'active = false\nmgmt_no_with_jurisdiction = "yes"\n')
        )


# --- 응답 모양 (docs/30 §2 `license_kinds`, T-132) ----------------------------------------------


def test_license_kinds_out_uses_registry_values_and_order() -> None:
    parsed = parse_registry(VALID)
    group = KindGroupOut(code="food", name="가상 예시 묶음", shape="circle")
    # 기록 순서·중복과 상관없이 등록표 순서로 한 번씩
    kinds, missing = license_kinds_out(
        ["virtual_shop", "virtual_food", "virtual_shop", "virtual_food"], parsed
    )
    assert kinds == [
        LicenseKindOut(
            code="virtual_food", name="가상 예시 음식점", label="가상 예시 식당", group=group
        ),
        # label이 없는 종류는 화면 이름 = 원천 이름
        LicenseKindOut(
            code="virtual_shop", name="가상 예시 상점", label="가상 예시 상점", group=group
        ),
    ]
    assert missing == []
    assert license_kinds_out([], parsed) == ([], [])


def test_license_kinds_out_leaves_out_unregistered_kinds() -> None:
    """등록표에 없는 종류는 이름을 지어내지 않고 목록에서 뺀다(ADR-003).

    빠진 코드는 따로 돌려준다(경고 로그용).
    """
    kinds, missing = license_kinds_out(["pub", "virtual_shop", "bar", "pub"], parse_registry(VALID))
    assert [kind.code for kind in kinds] == ["virtual_shop"]
    assert missing == ["bar", "pub"]


def test_registry_ordered_keeps_unregistered_codes_after_registered_ones() -> None:
    """층 목록의 영업 중 업종 코드(T-133).

    한 번씩 등록표 순서, 등록표에 없는 코드는 그 뒤에 코드 순.
    """
    parsed = parse_registry(VALID)
    codes = ["pub", "virtual_shop", "bar", "virtual_food", "pub", "virtual_shop"]
    assert registry_ordered(codes, parsed) == ["virtual_food", "virtual_shop", "bar", "pub"]
    assert registry_ordered([], parsed) == []
    assert registry_ordered(["bakery", "general_restaurant"]) == ["general_restaurant", "bakery"]


def test_license_kinds_out_defaults_to_repository_registry() -> None:
    kinds, missing = license_kinds_out(["bakery"])
    assert missing == []
    assert [kind.model_dump() for kind in kinds] == [
        {
            "code": "bakery",
            "name": "제과점영업",
            "label": "제과점",
            "group": {
                "code": "food",
                "name": registry().group("food").name,
                "shape": registry().group("food").shape,
            },
        }
    ]


def test_license_kind_out_rejects_unknown_fields() -> None:
    """응답 모델은 모르는 필드를 받지 않는다(extra="forbid")."""
    with pytest.raises(ValueError, match="extra"):
        KindGroupOut.model_validate(
            {"code": "food", "name": "가상", "shape": "circle", "color": "red"}
        )
    with pytest.raises(ValueError, match="extra"):
        LicenseKindOut.model_validate(
            {
                "code": "virtual_food",
                "name": "가상",
                "label": "가상",
                "group": {"code": "food", "name": "가상", "shape": "circle"},
                "dataset": "99999999",
            }
        )


def test_display_only_kinds_are_those_without_a_base_rate_group() -> None:
    """표시 전용 종류(T-140): 셈 묶음이 display_only인 종류 — 검증 실패를 따로 두는 종류다."""
    parsed = parse_registry(VALID)
    assert parsed.display_only(["virtual_food", "virtual_shop", "unlisted"]) == {
        "virtual_shop",
        "unlisted",
    }
    assert registry().display_only(FOOD3_KINDS) == frozenset()
