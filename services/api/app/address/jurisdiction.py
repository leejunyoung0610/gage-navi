"""인허가 원천의 `개방자치단체코드`(관할) → 서울 구 이름 (T-138, docs/10 §2.1).

원천 파일에는 관할 코드만 있고 이름이 없다. 이 표는 data/README.md "관할 코드와 구 이름"(T-016)
표와 같다 — 2026-10 식품 3종 `license_record` 704,116건에서 25개 코드 모두 그 관할 기록 주소의
99.97% 이상이 한 구 이름이었다. 두 표가 같은지는 `tests/unit/test_jurisdiction.py`가 본다.

쓰는 곳: 시도·구 없이 적힌 옛 지번주소(`효제동298-1`)에 구를 채울 때(docs/10 §2.1)와, 그런 행을 서울
행으로 볼지 정할 때(docs/10 §1.1). 주소에 구가 적혀 있으면 이 표를 쓰지 않는다.
"""

from collections.abc import Mapping
from types import MappingProxyType

SEOUL_JURISDICTION_SIGUNGU: Mapping[str, str] = MappingProxyType(
    {
        "3000000": "종로구",
        "3010000": "중구",
        "3020000": "용산구",
        "3030000": "성동구",
        "3040000": "광진구",
        "3050000": "동대문구",
        "3060000": "중랑구",
        "3070000": "성북구",
        "3080000": "강북구",
        "3090000": "도봉구",
        "3100000": "노원구",
        "3110000": "은평구",
        "3120000": "서대문구",
        "3130000": "마포구",
        "3140000": "양천구",
        "3150000": "강서구",
        "3160000": "구로구",
        "3170000": "금천구",
        "3180000": "영등포구",
        "3190000": "동작구",
        "3200000": "관악구",
        "3210000": "서초구",
        "3220000": "강남구",
        "3230000": "송파구",
        "3240000": "강동구",
    }
)

# 서울 구 이름 25개 (옛 표기 정규식이 구를 알아보는 데 쓴다)
SEOUL_SIGUNGU = frozenset(SEOUL_JURISDICTION_SIGUNGU.values())


def jurisdiction_sigungu(code: str | None) -> str | None:
    """관할 코드 → 구 이름. 표에 없거나 비었으면 `None` (추측하지 않는다 — ADR-003)."""
    if code is None:
        return None
    return SEOUL_JURISDICTION_SIGUNGU.get(code.strip())
