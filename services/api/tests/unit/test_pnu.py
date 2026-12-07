"""지번주소 → PNU (docs/10 §2.1).

여기의 법정동코드는 모두 가상 예시다(99로 시작). 실제 코드는 `legal_dong` 테이블에만 있다.
"""

import pytest

from app.address.pnu import (
    FAIL_AMBIGUOUS,
    FAIL_DONG_NOT_FOUND,
    FAIL_REGEX_MISMATCH,
    JibunParts,
    LegalDongIndex,
    build_pnu,
    is_seoul_address,
    parse_jibun,
    to_pnu,
)

# 가상 예시 코드
HWAYANG = "9921510500"
GWANGJANG = "9921510400"
EULJIRO3 = "9914012300"
JONGNO1 = "9911012600"
JAYANG = "9921510300"
GUUI = "9921510200"
GUNJA = "9921510100"

INDEX = LegalDongIndex.from_rows(
    [
        (HWAYANG, "서울특별시 광진구 화양동", False),
        (GWANGJANG, "서울특별시 광진구 광장동", False),
        (EULJIRO3, "서울특별시 중구 을지로3가", False),
        (JONGNO1, "서울특별시 종로구 종로1가", False),
        (JAYANG, "서울특별시 광진구 자양동", False),
        (GUUI, "서울특별시 광진구 구의동", False),
        (GUNJA, "서울특별시 광진구 군자동", False),
        # 현행 1 + 폐지 1 → 현행
        ("9930010100", "서울특별시 가상구 현행폐지동", False),
        ("9930010199", "서울특별시 가상구 현행폐지동", True),
        # 폐지만 1
        ("9930010200", "서울특별시 가상구 폐지동", True),
        # 현행 2
        ("9930010300", "서울특별시 가상구 중복동", False),
        ("9930010301", "서울특별시 가상구 중복동", False),
        # 폐지만 2
        ("9930010400", "서울특별시 가상구 폐지중복동", True),
        ("9930010401", "서울특별시 가상구 폐지중복동", True),
    ]
)


def pnu_of(addr: str) -> str | None:
    parts = parse_jibun(addr)
    assert parts is not None
    return to_pnu(parts, INDEX)


# --- docs/10 §2.1 표 ---


def test_doc_main_and_sub() -> None:
    assert pnu_of("서울특별시 광진구 화양동 47-1 ") == HWAYANG + "1" + "0047" + "0001"


def test_doc_sub_zero_is_0000() -> None:
    assert pnu_of("서울특별시 광진구 광장동 110-0") == GWANGJANG + "1" + "0110" + "0000"


def test_doc_san() -> None:
    assert pnu_of("서울특별시 광진구 광장동 산 21") == GWANGJANG + "2" + "0021" + "0000"


def test_doc_dong_name_with_digit_euljiro3ga() -> None:
    parts = parse_jibun("서울특별시 중구 을지로3가 296-1")
    assert parts is not None
    assert parts.dong == "을지로3가"
    assert to_pnu(parts, INDEX) == EULJIRO3 + "1" + "0296" + "0001"


def test_doc_dong_name_with_digit_jongno1ga() -> None:
    parts = parse_jibun("서울특별시 종로구 종로1가 24")
    assert parts is not None
    assert parts.dong == "종로1가"
    assert to_pnu(parts, INDEX) == JONGNO1 + "1" + "0024" + "0000"


def test_doc_tail_building_and_floor() -> None:
    parts = parse_jibun("서울특별시 광진구 자양동 227-342 롯데백화점스타시티점 지하1층")
    assert parts is not None
    assert parts.tail == "롯데백화점스타시티점 지하1층"
    assert to_pnu(parts, INDEX) == JAYANG + "1" + "0227" + "0342"


def test_doc_tail_with_commas() -> None:
    parts = parse_jibun("서울특별시 광진구 구의동 631-1 프라임 상가 1층 124, 134,135")
    assert parts is not None
    assert parts.tail == "프라임 상가 1층 124, 134,135"
    assert to_pnu(parts, INDEX) == GUUI + "1" + "0631" + "0001"


def test_doc_multiple_spaces_are_normalized() -> None:
    assert pnu_of("서울특별시  광진구   군자동 49-19") == GUNJA + "1" + "0049" + "0019"


# --- 추가: 파싱 ---


def test_parts_fields() -> None:
    assert parse_jibun("서울특별시 광진구 화양동 47-1") == JibunParts(
        sigungu="광진구", dong="화양동", is_san=False, main=47, sub=1, tail=""
    )


def test_san_without_space() -> None:
    parts = parse_jibun("서울특별시 광진구 광장동 산21-3")
    assert parts is not None
    assert (parts.is_san, parts.main, parts.sub) == (True, 21, 3)


def test_tab_and_newline_count_as_spaces() -> None:
    parts = parse_jibun("서울특별시\t광진구 화양동\n47-1  2층")
    assert parts is not None
    assert (parts.main, parts.sub, parts.tail) == (47, 1, "2층")


def test_tail_directly_after_number() -> None:
    parts = parse_jibun("서울특별시 광진구 화양동 47-1번지 1층")
    assert parts is not None
    assert (parts.main, parts.sub, parts.tail) == (47, 1, "번지 1층")


def test_leading_zeros_in_numbers() -> None:
    parts = parse_jibun("서울특별시 광진구 화양동 0047-0001")
    assert parts is not None
    assert (parts.main, parts.sub) == (47, 1)


def test_four_digit_main_and_sub_fit() -> None:
    assert pnu_of("서울특별시 광진구 화양동 9999-9999") == HWAYANG + "1" + "9999" + "9999"


@pytest.mark.parametrize(
    "addr",
    [
        "",
        "   ",
        "서울특별시 광진구 화양동",  # 번지 없음
        "서울특별시 광진구 화양동 일대",  # 번지 자리에 글자
        "경기도 성남시 분당구 정자동 178-1",  # 서울 아님
        # 지번 칸에 도로명: 정규식은 통과하고 조회에서 실패한다
        "서울특별시 광진구 능동로 120",
        "광진구 화양동 47-1",  # 시도 없음
        "서울특별시 광진구 화양동 12345-1",  # 본번 5자리
        "서울특별시 광진구 화양동 47-12345",  # 부번 5자리
    ],
)
def test_regex_mismatch_or_lookup_failure(addr: str) -> None:
    result = build_pnu(addr, INDEX)
    assert result.pnu is None
    assert result.failure in (FAIL_REGEX_MISMATCH, FAIL_DONG_NOT_FOUND)


def test_none_address_is_regex_mismatch() -> None:
    assert build_pnu(None, INDEX).failure == FAIL_REGEX_MISMATCH


def test_missing_number_is_regex_mismatch() -> None:
    assert build_pnu("서울특별시 광진구 화양동", INDEX).failure == FAIL_REGEX_MISMATCH


def test_overflowing_main_is_regex_mismatch() -> None:
    assert parse_jibun("서울특별시 광진구 화양동 12345-1") is None


def test_road_address_in_jibun_column_is_dong_not_found() -> None:
    result = build_pnu("서울특별시 광진구 능동로 120", INDEX)
    assert (result.pnu, result.failure) == (None, FAIL_DONG_NOT_FOUND)


# --- 추가: 법정동코드 조회 (같은 이름에 코드 여럿) ---


def test_unknown_dong_is_dong_not_found() -> None:
    result = build_pnu("서울특별시 광진구 없는동 1-1", INDEX)
    assert (result.pnu, result.failure) == (None, FAIL_DONG_NOT_FOUND)


def test_current_code_wins_over_abolished() -> None:
    result = build_pnu("서울특별시 가상구 현행폐지동 10-2", INDEX)
    assert result.pnu == "9930010100" + "1" + "0010" + "0002"
    assert result.failure is None
    assert result.abolished_only is False


def test_abolished_only_builds_pnu_and_is_flagged() -> None:
    result = build_pnu("서울특별시 가상구 폐지동 10-2", INDEX)
    assert result.pnu == "9930010200" + "1" + "0010" + "0002"
    assert result.failure is None
    assert result.abolished_only is True


def test_two_current_codes_are_ambiguous() -> None:
    result = build_pnu("서울특별시 가상구 중복동 10-2", INDEX)
    assert (result.pnu, result.failure) == (None, FAIL_AMBIGUOUS)


def test_two_abolished_codes_without_current_are_ambiguous() -> None:
    result = build_pnu("서울특별시 가상구 폐지중복동 10-2", INDEX)
    assert (result.pnu, result.failure) == (None, FAIL_AMBIGUOUS)


def test_to_pnu_returns_none_when_ambiguous() -> None:
    parts = parse_jibun("서울특별시 가상구 중복동 10-2")
    assert parts is not None
    assert to_pnu(parts, INDEX) is None


def test_pnu_is_always_19_digits() -> None:
    for addr in (
        "서울특별시 광진구 화양동 1",
        "서울특별시 광진구 광장동 산 9999-9999",
        "서울특별시 중구 을지로3가 296-1 지하1층",
    ):
        pnu = pnu_of(addr)
        assert pnu is not None
        assert len(pnu) == 19
        assert pnu.isdigit()


# --- 옛 표기 (T-138, docs/10 §2.1 "옛 표기") ---
# 아래 법정동코드도 가상 예시다. 구 이름은 서울 25개 구 이름이어야 옛 표기 규칙이 구로 읽는다.

LEGACY_INDEX = LegalDongIndex.from_rows(
    [
        ("9911016700", "서울특별시 종로구 효제동", False),
        ("9911016500", "서울특별시 종로구 종로5가", False),
        ("9911017000", "서울특별시 종로구 연건동", False),
        ("9935010600", "서울특별시 노원구 상계동", False),
        ("9921510500", "서울특별시 광진구 광장동", False),
        ("9965010800", "서울특별시 서초구 염곡동", False),
        ("9953010200", "서울특별시 구로구 구로동", False),
        ("9968011000", "서울특별시 강남구 압구정동", False),
        ("9914017400", "서울특별시 중구 의주로2가", False),
        # 같은 이름의 법정동이 두 구에 있다(실제 법정동 파일과 같은 모양 — 코드는 가상)
        ("9968010700", "서울특별시 강남구 신사동", False),
        ("9938011400", "서울특별시 은평구 신사동", False),
        ("9944012400", "서울특별시 마포구 신정동", False),
        ("9947010100", "서울특별시 양천구 신정동", False),
    ]
)


def legacy_pnu(addr: str, fallback: str | None = None) -> str | None:
    return build_pnu(addr, LEGACY_INDEX, fallback).pnu


def test_legacy_without_sido_and_sigungu_uses_fallback() -> None:
    parts = parse_jibun("효제동298-1", "종로구")
    assert parts == JibunParts(
        sigungu="종로구",
        dong="효제동",
        is_san=False,
        main=298,
        sub=1,
        tail="",
        legacy=True,
        sigungu_filled=True,
    )
    assert legacy_pnu("효제동298-1", "종로구") == "9911016700" + "1" + "0298" + "0001"


def test_legacy_without_sigungu_and_without_fallback_is_unread() -> None:
    assert parse_jibun("효제동298-1") is None
    assert build_pnu("효제동298-1", LEGACY_INDEX).failure == FAIL_REGEX_MISMATCH


def test_legacy_number_glued_to_dong_name() -> None:
    parts = parse_jibun("서울특별시 종로구 종로5가182-4")
    assert parts is not None
    assert (parts.sigungu, parts.dong, parts.main, parts.sub, parts.tail) == (
        "종로구",
        "종로5가",
        182,
        4,
        "",
    )
    assert (parts.legacy, parts.sigungu_filled) == (True, False)


def test_legacy_glued_number_with_floor_after_it() -> None:
    """표준 정규식은 `dong` = `종로5가182-4`, 번지 3으로 읽는다 — 법정동 모양이 아니라 다시
    읽는다."""
    parts = parse_jibun("서울특별시 종로구 종로5가182-4 3층")
    assert parts is not None
    assert (parts.dong, parts.main, parts.sub, parts.tail) == ("종로5가", 182, 4, "3층")


def test_legacy_sido_sigungu_dong_glued_together() -> None:
    assert legacy_pnu("서울특별시노원구상계동 12-3") == "9935010600" + "1" + "0012" + "0003"


def test_legacy_short_sido_names() -> None:
    # `서울시`, 구 없음 → 관할 구
    assert legacy_pnu("서울시 광장동 484", "광진구") == "9921510500" + "1" + "0484" + "0000"
    # `서울`, 적힌 구가 관할과 다르면 적힌 구
    parts = parse_jibun("서울 서초구 염곡동 102-1", "강남구")
    assert parts is not None
    assert (parts.sigungu, parts.sigungu_filled) == ("서초구", False)
    assert legacy_pnu("서울 서초구 염곡동 102-1", "강남구") == "9965010800" + "1" + "0102" + "0001"


def test_legacy_other_parcels_keep_first_parcel() -> None:
    parts = parse_jibun("연건동28-21외4필지", "종로구")
    assert parts is not None
    assert (parts.main, parts.sub, parts.tail) == (28, 21, "외4필지")


def test_legacy_san_glued() -> None:
    parts = parse_jibun("상계동산133-16 신동아상가", "노원구")
    assert parts is not None
    assert (parts.is_san, parts.main, parts.sub, parts.tail) == (True, 133, 16, "신동아상가")


def test_legacy_sigungu_name_with_two_gu_characters() -> None:
    assert legacy_pnu("구로구구로동 5", "구로구") == "9953010200" + "1" + "0005" + "0000"
    assert legacy_pnu("서울특별시구로구구로동 5") == "9953010200" + "1" + "0005" + "0000"


def test_legacy_does_not_split_gu_inside_dong_name() -> None:
    """`압구정동`의 `압구`는 서울 구 이름이 아니라 구로 읽지 않는다."""
    parts = parse_jibun("압구정동 1-1", "강남구")
    assert parts is not None
    assert (parts.sigungu, parts.dong) == ("강남구", "압구정동")


def test_legacy_does_not_cut_n_ga_from_dong_name() -> None:
    """번지 없는 `의주로2가`를 `의주로` + 번지 2 + 꼬리 `가`로 읽지 않는다."""
    assert parse_jibun("서울특별시 중구 의주로2가") is None
    assert parse_jibun("서울특별시 중구 의주로2가 ") is None


@pytest.mark.parametrize(
    "addr",
    [
        "서울특별시 종로구 종로1가 교보생명빌딩 10층",  # 번지 없음
        "역삼동 대치빌딩",  # 번지 없음
        "경기도 성남시 분당구 정자동 178-1",  # 서울 아님
        "중계본동택지개발지구3-15 영광프라자105",  # 동 이름 뒤에 한글이 붙음
    ],
)
def test_legacy_without_number_is_unread(addr: str) -> None:
    assert parse_jibun(addr, "강남구") is None


def test_legacy_admin_dong_name_fails_lookup() -> None:
    """행정동 이름은 법정동으로 바꾸지 않는다 — 읽기는 하고 조회에서 실패한다(docs/10 §2.1)."""
    parts = parse_jibun("상계1동 1256", "노원구")
    assert parts is not None and parts.dong == "상계1동"
    result = build_pnu("상계1동 1256", LEGACY_INDEX, "노원구")
    assert (result.pnu, result.failure) == (None, FAIL_DONG_NOT_FOUND)


@pytest.mark.parametrize(
    ("fallback", "expected"),
    [
        ("강남구", "9968010700" + "1" + "0012" + "0003"),
        ("은평구", "9938011400" + "1" + "0012" + "0003"),
        ("관악구", None),  # 관악구 신사동은 행정동 — 다른 구의 신사동을 고르지 않는다
        (None, None),  # 관할 구를 모르면 읽지 않는다
    ],
)
def test_same_dong_name_in_several_sigungu_uses_only_jurisdiction(
    fallback: str | None, expected: str | None
) -> None:
    """동 이름만으로 구를 고르지 않는다(docs/10 §2.1). 신사동: 강남구·은평구."""
    assert legacy_pnu("신사동 12-3", fallback) == expected


def test_same_dong_name_written_sigungu_wins_over_jurisdiction() -> None:
    assert legacy_pnu("양천구 신정동 1-1", "마포구") == "9947010100" + "1" + "0001" + "0001"
    assert legacy_pnu("신정동 1-1", "마포구") == "9944012400" + "1" + "0001" + "0001"


def test_legacy_without_sido_needs_jurisdiction_even_with_sigungu() -> None:
    """`중구`·`강서구`는 다른 시도에도 있어 시도 없이 적힌 구만으로는 서울로 읽지 않는다."""
    assert parse_jibun("양천구 신정동 1-1") is None
    assert parse_jibun("서울특별시 광진구 광장동484") is not None  # 시도가 적혀 있다


def test_standard_addresses_ignore_fallback_and_are_not_legacy() -> None:
    parts = parse_jibun("서울특별시 광진구 화양동 47-1", "강남구")
    assert parts == JibunParts(
        sigungu="광진구", dong="화양동", is_san=False, main=47, sub=1, tail=""
    )
    assert parts is not None and parts.legacy is False


# --- 서울 행 판정 (docs/10 §1.1 옛 표기 예외) ---


@pytest.mark.parametrize(
    ("jibun", "road", "fallback", "expected"),
    [
        ("서울특별시 광진구 화양동 47-1", "", None, True),
        ("", "서울특별시 광진구 능동로 120", None, True),
        ("효제동298-1", "", "종로구", True),
        ("효제동298-1", "", None, False),  # 관할 구를 모름
        ("서울시 광진구 화양동 48-25", "", None, True),  # 시도가 적혀 있다
        ("서울 서초구 염곡동 102-1", "", None, True),
        ("상계1동 1256", "", "노원구", True),  # 행정동이어도 서울 행(PNU 실패로 센다)
        ("역삼동 대치빌딩", "", "강남구", True),  # 번지 없어도 서울 행
        ("상계5동산133-16 신동아A단지내상가", "", "노원구", True),
        (" 서울특별시 중구 남대문로4가 3-4", "", None, True),  # 앞 공백
        ("경기도 광주시 신현동 383-7", "", "중구", False),
        ("부산광역시 수영구 남천동 36-7", "", "강남구", False),
        ("신현동 383-7", "경기도 광주시 신현로 109", "중구", False),  # 두 주소가 어긋남
        ("중계본동택지개발지구3-15 영광프라자105", "", "노원구", False),
        ("", "", "강남구", False),
    ],
)
def test_is_seoul_address(jibun: str, road: str, fallback: str | None, expected: bool) -> None:
    assert is_seoul_address(jibun, road, fallback) is expected


@pytest.mark.parametrize(
    ("addr", "expected"),
    [
        ("상가동 111호", None),  # 건물 동 이름 + 호수 — 번지가 아니다
        ("본동 101호", None),  # `본동`은 동작구 법정동이기도 하다
        ("신사동 638-2호,3호 반도빌딩 1층 101호", (638, 2, "호,3호 반도빌딩 1층 101호")),
        ("이촌동 300번지 15호", (300, 0, "번지 15호")),  # 꼬리 `번지 N호`는 지금처럼(남은 것)
    ],
)
def test_legacy_number_followed_by_ho(addr: str, expected: tuple[int, int, str] | None) -> None:
    parts = parse_jibun(addr, "동작구")
    assert (None if parts is None else (parts.main, parts.sub, parts.tail)) == expected
