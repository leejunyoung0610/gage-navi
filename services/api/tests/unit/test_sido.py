"""시도 이름 표와 서울 밖 시도 이름으로 시작하는 지번 (T-139, docs/10 §1.1·§2.1)."""

import os
from pathlib import Path

import pytest

from app.address.legal_dong_file import read_file
from app.address.pnu import SIDO, is_seoul_address, parse_jibun
from app.address.sido import SIDO_NAMES, other_sido_names

REPO_ROOT = Path(__file__).resolve().parents[4]
LEGAL_DONG = Path(
    os.environ.get("LEGAL_DONG_CSV")
    or REPO_ROOT / "data" / "raw" / "2026-10-12" / "국토교통부_전국 법정동_20260630.csv"
)
# 법정동 파일(2026-06-30)의 `시도명` 16개 — 표의 열쇠가 이것과 같아야 한다
FILE_SIDO = {
    "서울특별시",
    "전남광주통합특별시",
    "부산광역시",
    "대구광역시",
    "인천광역시",
    "대전광역시",
    "울산광역시",
    "세종특별자치시",
    "경기도",
    "충청북도",
    "충청남도",
    "경상북도",
    "경상남도",
    "제주특별자치도",
    "강원특별자치도",
    "전북특별자치도",
}


def test_table_keys_are_the_legal_dong_file_sido_names() -> None:
    assert set(SIDO_NAMES) == FILE_SIDO
    # 정식 이름은 자기 이름 목록에 들어 있다
    assert all(sido in names for sido, names in SIDO_NAMES.items())


def test_seoul_forms_are_the_legacy_sido_names() -> None:
    """`서울시`·`서울`을 `서울특별시`로 읽는 옛 표기 규칙(docs/10 §2.1)과 같은 세 이름."""
    assert set(SIDO_NAMES[SIDO]) == {"서울특별시", "서울시", "서울"}


def test_a_name_belongs_to_one_sido_only() -> None:
    names = [name for forms in SIDO_NAMES.values() for name in forms]
    assert len(names) == len(set(names))


def test_other_sido_names_exclude_seoul_and_are_longest_first() -> None:
    others = other_sido_names(SIDO)
    assert not {"서울특별시", "서울시", "서울"} & set(others)
    assert {"경기도", "경기", "부산광역시", "부산시", "부산", "세종", "강원도"} <= set(others)
    assert [len(name) for name in others] == sorted((len(name) for name in others), reverse=True)
    with pytest.raises(KeyError):
        other_sido_names("가상특별시")


@pytest.mark.parametrize(
    "jibun",
    [
        "경기도고양시덕양구화정동 123-4",
        "부산광역시서구아미동2가 123",
        "부산시서구아미동2가 123",
        "경기고양시덕양구화정동 1",
        "인천남동구구월동 1",
        "세종특별자치시보람동 1",
        "세종시보람동 1",
        "세종보람동 1",
        "강원도춘천시효자동 1",
        "광주광역시서구치평동 1",
        "  경기도고양시덕양구화정동 123-4 2층",  # 앞 공백
        "부산광역시중구중앙동 1",  # 서울에도 있는 구 이름이 시도 뒤에 붙어 있다
    ],
)
def test_glued_other_sido_address_is_not_seoul(jibun: str) -> None:
    """붙여 쓴 서울 밖 주소는 옛 표기 예외로 서울 행이 되지 않는다(T-139).

    관할 코드가 서울 구여도 그렇다.
    """
    assert is_seoul_address(jibun, "", "종로구") is False
    assert parse_jibun(jibun, "종로구") is None


@pytest.mark.parametrize(
    "jibun",
    ["경기도 고양시 덕양구 화정동 123-4", "부산 서구 아미동2가 123", "인천광역시 남동구 구월동 1"],
)
def test_spaced_other_sido_address_stays_non_seoul(jibun: str) -> None:
    assert is_seoul_address(jibun, "", "종로구") is False
    assert parse_jibun(jibun, "종로구") is None


def test_seoul_dong_starting_with_a_sido_short_name_is_still_seoul() -> None:
    """종로구 법정동 `세종로`는 `세종`으로 시작하지만 뒤의 `로`가 법정동 모양이 아니다."""
    for jibun in ("세종로 1-68", "세종로1-68", "종로구세종로 1-68", "서울특별시 종로구 세종로1-68"):
        assert is_seoul_address(jibun, "", "종로구") is True
        parts = parse_jibun(jibun, "종로구")
        assert parts is not None and (parts.sigungu, parts.dong) == ("종로구", "세종로"), jibun


def test_road_seoul_row_with_glued_other_sido_jibun_is_regex_mismatch() -> None:
    """도로명주소가 서울이라 서울 행이어도 지번은 옛 표기로 읽지 않는다(docs/10 §2.1)."""
    jibun = "경기도고양시덕양구화정동 123-4"
    assert is_seoul_address(jibun, "서울특별시 종로구 가상로 1", "종로구") is True
    assert parse_jibun(jibun, "종로구") is None


def test_no_seoul_legal_dong_name_is_caught_by_the_other_sido_rule() -> None:
    """서울 법정동 이름 모두가 옛 표기(시도·구 없음 / 구를 붙여 씀)로 서울 행이고 읽힌다.

    표에 이름을 더해도 서울 법정동이 서울 밖으로 빠지지 않는지 본다(`app/address/sido.py`).
    """
    if not LEGAL_DONG.exists():
        pytest.skip(f"법정동 파일이 없어 건너뜀: {LEGAL_DONG} (data/README.md 참고)")
    dongs, _ = read_file(LEGAL_DONG)
    seoul = {(d.sigungu, d.eupmyeondong) for d in dongs if d.sido == SIDO and d.eupmyeondong}
    assert len(seoul) == 467  # 2026-06-30 파일 (docs/10 §2.1)
    caught = [
        jibun
        for sigungu, dong in sorted(seoul)
        if sigungu is not None and dong is not None
        for jibun in (f"{dong} 1-1", f"{dong}1-1", f"{sigungu}{dong} 1-1")
        if not is_seoul_address(jibun, "", sigungu) or parse_jibun(jibun, sigungu) is None
    ]
    assert caught == []
