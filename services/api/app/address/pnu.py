"""지번주소 → PNU 19자리 (docs/10 §2.1).

PNU = 법정동코드(10) + 산 여부(일반 '1', 산 '2') + 본번(4) + 부번(4).
여기는 순수 함수만 둔다. `legal_dong` 행은 호출하는 쪽이 읽어 `LegalDongIndex`로 넘긴다.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from app.address.jurisdiction import SEOUL_SIGUNGU
from app.address.sido import SIDO_NAMES, other_sido_names

FAIL_REGEX_MISMATCH = "regex_mismatch"
FAIL_DONG_NOT_FOUND = "dong_not_found"
FAIL_AMBIGUOUS = "ambiguous"

SIDO = "서울특별시"

_WHITESPACE = re.compile(r"\s+")
_JIBUN = re.compile(
    r"^서울특별시\s+(?P<sigungu>\S+구)\s+(?P<dong>\S+)\s+"
    r"(?P<san>산\s*)?(?P<main>\d+)(?:-(?P<sub>\d+))?(?P<tail>.*)$"
)
_NUMBER_MAX = 9999  # 본번·부번은 PNU에서 4자리씩이다

# ---- 옛 표기 (T-138, docs/10 §2.1 "옛 표기") — 위 정규식에 맞지 않을 때만 쓴다
# 서울 법정동 467개가 모두 이 모양이다(…동, …N가, 상도1동, 세종로)
_DONG = r"[가-힣]+(?:\d+가|\d*동|로)"
_DONG_SHAPE = re.compile(_DONG)
# 긴 이름부터 — 같은 글자로 시작하는 짧은 이름이 먼저 잡히지 않게
_SIGUNGU_NAMES = "|".join(sorted(SEOUL_SIGUNGU, key=lambda name: (-len(name), name)))
# `서울특별시`·`서울시`·`서울` (긴 이름부터)
_SIDO_FORMS = "|".join(sorted(SIDO_NAMES[SIDO], key=lambda name: (-len(name), name)))
_LEGACY_SIDO = rf"(?:(?P<sido>{_SIDO_FORMS})\s*)?"
_LEGACY_SIGUNGU = rf"(?:(?P<sigungu>{_SIGUNGU_NAMES})\s*)?"
_LEGACY = re.compile(
    rf"^{_LEGACY_SIDO}{_LEGACY_SIGUNGU}"
    # 동 이름 바로 뒤의 N가·N동은 동 이름의 일부다(`의주로2가`를 `의주로` + 2로 읽지 않는다)
    rf"(?P<dong>{_DONG})(?!\d+가|\d+동)\s*"
    # 부번 없이 `호`가 바로 붙은 번호는 호수다(`상가동 111호` — `본동`은 동작구 법정동이기도 하다)
    r"(?P<san>산\s*)?(?P<main>\d+)(?!\d)(?:-(?P<sub>\d+)|(?!\s*호))(?P<tail>.*)$"
)
# 서울 행 판정(docs/10 §1.1)에 쓰는 머리. 동 이름 뒤는 한글이 아니어야 한다(`산` + 숫자는 된다)
_LEGACY_HEAD = re.compile(
    rf"^{_LEGACY_SIDO}{_LEGACY_SIGUNGU}(?P<dong>{_DONG})(?=$|[^가-힣]|산\s*\d)"
)
# 서울 밖 시도 이름 (T-139, docs/10 §1.1) — 긴 이름부터
_OTHER_SIDO = other_sido_names(SIDO)


def _starts_with_other_sido(match: re.Match[str]) -> bool:
    """옛 표기 머리가 시도·구 없이 서울 밖 시도 이름 + 법정동 모양 이름으로 시작한다 (T-139).

    `경기도고양시덕양구화정동` = `경기도` + `고양시덕양구화정동` — 붙여 쓴 서울 밖 주소다. 종로구
    법정동 `세종로`는 `세종` 뒤의 `로`가 법정동 모양이 아니라 해당하지 않는다(docs/10 §1.1).
    """
    if match["sido"] is not None or match["sigungu"] is not None:
        return False
    dong = match["dong"]
    return any(
        dong.startswith(name) and _DONG_SHAPE.fullmatch(dong, len(name)) is not None
        for name in _OTHER_SIDO
    )


@dataclass(frozen=True)
class JibunParts:
    sigungu: str
    dong: str
    is_san: bool
    main: int
    sub: int  # 부번이 없거나 0이면 0
    tail: str  # 번지 뒤 나머지. 층·호 파싱에 쓴다
    legacy: bool = False  # 옛 표기 규칙으로 읽었다 (docs/10 §2.1)
    sigungu_filled: bool = False  # 주소에 구가 없어 관할 코드의 구를 썼다

    @property
    def full_name(self) -> str:
        return f"{SIDO} {self.sigungu} {self.dong}"


@dataclass(frozen=True)
class CodeLookup:
    code: str | None
    failure: str | None
    abolished_only: bool = False  # 현행 코드가 없어 폐지 코드를 썼다


@dataclass(frozen=True)
class PnuResult:
    pnu: str | None
    failure: str | None
    abolished_only: bool = False


class LegalDongIndex:
    """`full_name` → 법정동코드 조회 표. 같은 이름에 코드가 여럿일 때의 규칙은 docs/10 §2.1."""

    def __init__(self, current: dict[str, list[str]], abolished: dict[str, list[str]]) -> None:
        self._current = current
        self._abolished = abolished

    @classmethod
    def from_rows(cls, rows: Iterable[tuple[str, str, bool]]) -> "LegalDongIndex":
        """`rows`: `(code, full_name, abolished)`."""
        current: dict[str, list[str]] = {}
        abolished: dict[str, list[str]] = {}
        for code, full_name, is_abolished in rows:
            (abolished if is_abolished else current).setdefault(full_name, []).append(code)
        return cls(current, abolished)

    def lookup(self, full_name: str) -> CodeLookup:
        current = self._current.get(full_name, [])
        if len(current) == 1:
            return CodeLookup(current[0], None)
        if len(current) > 1:
            return CodeLookup(None, FAIL_AMBIGUOUS)
        abolished = self._abolished.get(full_name, [])
        if len(abolished) == 1:
            return CodeLookup(abolished[0], None, abolished_only=True)
        if len(abolished) > 1:
            return CodeLookup(None, FAIL_AMBIGUOUS)
        return CodeLookup(None, FAIL_DONG_NOT_FOUND)


def parse_jibun(addr: str | None, fallback_sigungu: str | None = None) -> JibunParts | None:
    """지번주소를 나눈다. 읽지 못하거나 본번·부번이 4자리를 넘으면 `None`.

    `fallback_sigungu`: 주소에 구가 없을 때 쓸 구(관할 코드의 구 — `jurisdiction_sigungu`).
    표준 정규식에 맞고 동 자리가 법정동 모양이면 그 결과를 그대로 쓴다(T-138 전과 같다). 표준
    정규식에 맞지 않거나, 맞아도 동 자리가 법정동 모양이 아니면 옛 표기 규칙으로 다시 읽는다 —
    그래서 `종로5가182-4 3층`처럼 표준 정규식에 맞던 주소도 결과가 달라질 수 있다. 옛 표기로도 읽지
    못하면 표준 정규식의 결과(있으면)를 쓴다(docs/10 §2.1).
    """
    if addr is None:
        return None
    text = _WHITESPACE.sub(" ", addr).strip()
    standard = _JIBUN.match(text)
    if standard is not None and _DONG_SHAPE.fullmatch(standard["dong"]):
        return _parts(standard, standard["sigungu"])
    legacy = _LEGACY.match(text)
    if legacy is not None and _starts_with_other_sido(legacy):
        legacy = None  # 서울 밖 시도 이름을 붙여 쓴 주소 (T-139, docs/10 §2.1)
    # 시도가 없으면 관할 구를 알아야 서울 주소로 읽는다 — 구가 적혀 있어도(`중구`·`강서구`는 다른
    # 시도에도 있다). 서울 행 판정(`is_seoul_address`)과 같은 조건
    if legacy is not None and (legacy["sido"] is not None or fallback_sigungu is not None):
        written = legacy["sigungu"]
        sigungu = written or fallback_sigungu
        if sigungu is not None:
            parts = _parts(legacy, sigungu, legacy=True, filled=written is None)
            if parts is not None:
                return parts
    return None if standard is None else _parts(standard, standard["sigungu"])


def _parts(
    match: re.Match[str], sigungu: str, *, legacy: bool = False, filled: bool = False
) -> JibunParts | None:
    main = int(match["main"])
    sub = int(match["sub"]) if match["sub"] is not None else 0
    if main > _NUMBER_MAX or sub > _NUMBER_MAX:
        return None
    return JibunParts(
        sigungu=sigungu,
        dong=match["dong"],
        is_san=match["san"] is not None,
        main=main,
        sub=sub,
        tail=match["tail"].strip(),
        legacy=legacy,
        sigungu_filled=filled,
    )


def is_seoul_address(jibun: str, road: str, fallback_sigungu: str | None) -> bool:
    """서울 행인가 (docs/10 §1.1).

    두 주소 중 하나가 `서울특별시`로 시작하면 서울. 아니면 도로명주소가 비었고 지번주소가 옛 표기의
    머리(시도·구는 없어도 된다 + 법정동 모양 이름)로 시작할 때 서울이다 — 시도가 없으면 관할 코드의
    구(`fallback_sigungu`)가 있어야 하고, 서울 밖 시도 이름을 붙여 쓴 머리가 아니어야 한다(T-139).
    번지가 없거나 동 이름이 법정동이 아니어도 서울 행이다(PNU 실패로 센다).
    """
    if jibun.startswith(SIDO) or road.startswith(SIDO):
        return True
    if road.strip():
        return False
    head = _LEGACY_HEAD.match(_WHITESPACE.sub(" ", jibun).strip())
    if head is None or _starts_with_other_sido(head):
        return False
    return head["sido"] is not None or fallback_sigungu is not None


def _format_pnu(code: str, parts: JibunParts) -> str:
    return f"{code}{'2' if parts.is_san else '1'}{parts.main:04d}{parts.sub:04d}"


def to_pnu(parts: JibunParts, index: LegalDongIndex) -> str | None:
    found = index.lookup(parts.full_name)
    return None if found.code is None else _format_pnu(found.code, parts)


def lot_pnu(dong_name: str, is_san: bool, main: int, sub: int, index: LegalDongIndex) -> str | None:
    """법정동 이름과 지번 → PNU. 코드를 찾지 못하면 `None` (주소 검색 `related_pnus`)."""
    found = index.lookup(dong_name)
    if found.code is None:
        return None
    return f"{found.code}{'2' if is_san else '1'}{main:04d}{sub:04d}"


def build_pnu(
    addr: str | None, index: LegalDongIndex, fallback_sigungu: str | None = None
) -> PnuResult:
    """주소 하나의 PNU와 실패 사유. 실패율 집계(docs/10 §2.1)에 쓴다."""
    parts = parse_jibun(addr, fallback_sigungu)
    if parts is None:
        return PnuResult(None, FAIL_REGEX_MISMATCH)
    found = index.lookup(parts.full_name)
    if found.code is None:
        return PnuResult(None, found.failure)
    return PnuResult(_format_pnu(found.code, parts), None, found.abolished_only)
