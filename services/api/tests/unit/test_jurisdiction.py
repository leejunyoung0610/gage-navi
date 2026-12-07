"""관할 코드 → 서울 구 이름 (T-138, docs/10 §2.1).

코드의 표(`app/address/jurisdiction.py`)가 data/README.md "관할 코드와 구 이름" 표(T-016 실측)와
같은지 본다. 한쪽만 고치면 이 시험이 실패한다.
"""

import re
from pathlib import Path

from app.address.jurisdiction import (
    SEOUL_JURISDICTION_SIGUNGU,
    SEOUL_SIGUNGU,
    jurisdiction_sigungu,
)

README = Path(__file__).resolve().parents[4] / "data" / "README.md"
_ROW = re.compile(r"^\| (\d{7}) \| (\S+구) \|")


def readme_table() -> dict[str, str]:
    text = README.read_text(encoding="utf-8")
    section = text.split("## 관할 코드와 구 이름", 1)[1].split("\n## ", 1)[0]
    return {
        match[1]: match[2]
        for line in section.splitlines()
        if (match := _ROW.match(line)) is not None
    }


def test_table_matches_data_readme() -> None:
    assert dict(SEOUL_JURISDICTION_SIGUNGU) == readme_table()


def test_twenty_five_distinct_sigungu() -> None:
    assert len(SEOUL_JURISDICTION_SIGUNGU) == 25
    assert len(SEOUL_SIGUNGU) == 25


def test_lookup_strips_and_does_not_guess() -> None:
    assert jurisdiction_sigungu(" 3000000 ") == "종로구"
    assert jurisdiction_sigungu("9999999") is None
    assert jurisdiction_sigungu("") is None
    assert jurisdiction_sigungu(None) is None
