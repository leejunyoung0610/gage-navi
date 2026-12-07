"""식품 3종 정규화 골든 (T-139).

고정 표본 `data/food3/*.csv`(업소·주소·관리번호·법정동코드 모두 가상 예시, 식품 3종 원천
파일과 같은 CP949·원문 컬럼 이름)를 종류별 형식으로 읽어(`read_kind_file`) 세 종류를 함께
`normalize()`한 결과가 `data/food3_normalize.json`과 같은지 본다 — 기록의 모든 컬럼, 폐업
처리 급증일, 종류별 집계.

**기대값은 사람이 손으로 계산한 값이 아니다.** `parse_version` 2026.12.2의
`main`(94a5db2)에서 `normalize()`가 낸 결과를 그대로 적었다. 목적은 식품 3종 결과가
말없이 바뀌는 것을 CI에서 잡는 것이다(T-111은 새 종류를 함께 적재하고 급증일을 기준율
그룹별로 센다 — docs/80 T-111 수용 기준). 원천 파일 전체 비교(2026-12-03 파일
707,955건)는 원천 파일이 있는 곳에서 PR마다 따로 한다(docs/10 §2.1).

표본에 든 것: 층(지번 꼬리·도로명 상세·범위·충돌·`0층`), 호(목록·가지번호·충돌, 꼬리 맨
앞 필지 목록의 알려진 한계), PNU(산, 폐지 코드만, 같은 이름 둘, 법정동이 아닌 동, 동
자리가 법정동 모양이 아닌 표준 표기, 본번 5자리, 지번 빈 값, 앞 공백·공백 여러 개),
서울 밖 행, 고정된 자리가 없는 업태, 편의점, 날짜 역전·형식 오류, 폐업일자 없음, 휴업,
면적(쉼표·빈 값·숫자 아님), 좌표(상자 밖·없음), 그리고 **세 종류를 합쳐야만 생기는
급증일**(마포구 2020-03-09: 일반음식점 20 + 휴게음식점 10 = 30건).

실패하면 기대값을 고치기 전에 무엇이 왜 바뀌었는지 먼저 찾는다(docs/50 §3과 같은 원칙).
정의를 바꾼 것이면(docs/10을 먼저 고치고 `parse_version`을 올린 경우) 바뀐 값을 PR에
적고 다시 쓴다:

    cd services/api && uv run python -m tests.golden.test_food3_normalize_golden --write
"""

import json
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pandas as pd

from app.address.pnu import LegalDongIndex
from app.location.ingest.file_measure import kind_for_file
from app.location.ingest.kind_format import read_kind_file
from app.location.kinds import FOOD3, registry
from app.location.normalize.records import LICENSE_TYPE, RECORD_COLUMNS, normalize

DATA = Path(__file__).with_name("data")
SAMPLE_DIR = DATA / "food3"
EXPECTED = DATA / "food3_normalize.json"
MADE_WITH = "2026.12.2"  # 기대값을 만든 `parse_version` (main 94a5db2)

# 가상 예시 법정동코드(99로 시작). 이름은 표본 주소와 맞춘다
INDEX = LegalDongIndex.from_rows(
    [
        ("9921510700", "서울특별시 광진구 화양동", False),
        ("9921510300", "서울특별시 광진구 자양동", False),
        ("9921510200", "서울특별시 광진구 구의동", False),
        ("9944012000", "서울특별시 마포구 서교동", False),
        ("9968010700", "서울특별시 강남구 신사동", False),
        # 현행 1 + 폐지 1 → 현행, 폐지만 1 → 폐지 코드, 현행 2 → ambiguous (docs/10 §2.1)
        ("9930010100", "서울특별시 가상구 현행폐지동", False),
        ("9930010199", "서울특별시 가상구 현행폐지동", True),
        ("9930010200", "서울특별시 가상구 폐지동", True),
        ("9930010300", "서울특별시 가상구 중복동", False),
        ("9930010301", "서울특별시 가상구 중복동", False),
    ]
)


def _plain(value: Any) -> Any:
    """JSON에 쓸 값. 날짜는 ISO, `Decimal`은 글자, numpy 값은 파이썬 값."""
    if value is None or isinstance(value, str | bool | int):
        return value
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, list):
        return [_plain(item) for item in value]
    if isinstance(value, dict):  # 집계의 값별 건수
        return {str(key): _plain(item) for key, item in value.items()}
    if hasattr(value, "item"):  # numpy bool·int·float
        return _plain(value.item())
    if isinstance(value, float):
        return value
    raise TypeError(f"골든에 쓸 수 없는 값: {value!r}")


def sample() -> pd.DataFrame:
    current = registry()
    frames = []
    for path in sorted(SAMPLE_DIR.glob("*.csv")):
        kind = kind_for_file(path, current)
        assert kind is not None and kind.base_rate_group == FOOD3, path.name
        frames.append(read_kind_file(path, kind))
    assert {str(code) for frame in frames for code in frame[LICENSE_TYPE]} == set(
        current.members(FOOD3)
    )
    return pd.concat(frames, ignore_index=True)


def actual() -> dict[str, Any]:
    result = normalize(sample(), INDEX)
    records = result.records.sort_values([LICENSE_TYPE, "mgmt_no"], kind="stable")
    surge = result.surge_days.sort_values(["jurisdiction_code", "closed_on"], kind="stable")
    return {
        "records": [
            {column: _plain(value) for column, value in zip(RECORD_COLUMNS, row, strict=True)}
            for row in records[list(RECORD_COLUMNS)].itertuples(index=False, name=None)
        ],
        "surge_days": [
            {str(column): _plain(value) for column, value in row.items()}
            for row in surge.to_dict("records")
        ],
        "surge_cells": result.surge_cells,
        "surge_dates": result.surge_dates,
        "stats": {
            code: {name: _plain(value) for name, value in vars(stat).items()}
            for code, stat in sorted(result.stats.items())
        },
    }


def expected() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(EXPECTED.read_text(encoding="utf-8"))
    assert loaded.pop("made_with_parse_version") == MADE_WITH
    loaded.pop("note")
    return loaded


def test_records_match_golden() -> None:
    got, want = actual(), expected()
    assert len(got["records"]) == len(want["records"])
    for got_record, want_record in zip(got["records"], want["records"], strict=True):
        assert got_record == want_record, want_record["mgmt_no"]


def test_surge_days_and_stats_match_golden() -> None:
    got, want = actual(), expected()
    assert got["surge_days"] == want["surge_days"]
    assert (got["surge_cells"], got["surge_dates"]) == (want["surge_cells"], want["surge_dates"])
    assert got["stats"] == want["stats"]


def test_surge_day_exists_only_when_food3_kinds_are_counted_together() -> None:
    """급증일은 식품 3종을 합쳐 센다(docs/10 §5).

    표본의 급증일은 일반음식점만으로는 30건이 안 된다.
    """
    raw = sample()
    together = normalize(raw, INDEX)
    alone = normalize(raw[raw[LICENSE_TYPE] == "general_restaurant"], INDEX)
    assert together.surge_cells == 1 and alone.surge_cells == 0


def test_food3_sample_never_takes_the_legacy_jibun_path() -> None:
    """식품 3종은 옛 표기 규칙(docs/10 §2.1)으로 읽는 행이 0이다.

    원천 2026-12-03 파일 707,955건도 0이다(T-139 실측). 표본에는 표준 정규식의 동 자리가
    법정동 모양이 아니라 옛 표기로 다시 읽어 보는 행(19번)이 있지만, 옛 표기로 읽히지 않아
    표준 결과를 쓴다.
    """
    stats = actual()["stats"]
    assert {code: stat["jibun_legacy"] for code, stat in stats.items()} == dict.fromkeys(stats, 0)
    assert all(stat["jibun_sigungu_filled"] == 0 for stat in stats.values())


def write() -> None:
    data = {
        "note": "T-139 식품 3종 정규화 골든. 사람이 계산한 값이 아니라 normalize() 결과다 — "
        "tests/golden/test_food3_normalize_golden.py 설명을 본다. 업소·주소·코드는 가상 예시",
        "made_with_parse_version": MADE_WITH,
        **actual(),
    }
    EXPECTED.write_text(
        json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(f"{EXPECTED} 다시 씀: 기록 {len(data['records'])}건")


if __name__ == "__main__":
    if sys.argv[1:] != ["--write"]:
        raise SystemExit("기대값을 다시 쓰려면 --write")
    write()
