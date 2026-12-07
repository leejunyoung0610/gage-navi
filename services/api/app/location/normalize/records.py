"""인허가 원본 행 → `license_record` 정규화 (docs/03 D1, docs/10 §1.1~§5, docs/50 §2).

순수 계산만 한다. DB 읽기·쓰기는 `app.location.normalize.job`.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import numpy as np
import numpy.typing as npt
import pandas as pd

from app.address.jurisdiction import jurisdiction_sigungu
from app.address.pnu import SIDO, LegalDongIndex, is_seoul_address, parse_jibun
from app.location.kinds import LicenseKind, Registry, registry
from app.location.normalize.bulk_closure import (
    CLOSED_ON,
    COUNT,
    JURISDICTION,
    MEDIAN,
    detect_bulk_days,
    flag_bulk_closure,
)
from app.location.normalize.coords import to_wgs84_arrays
from app.location.normalize.floor_parser import floor_from_columns, parse_floor, road_detail
from app.location.normalize.ho_parser import parse_ho
from app.location.source_columns import AREA as AREA_COLUMN
from app.location.source_columns import CANCELLED_ON as CANCELLED_ON_COLUMN
from app.location.source_columns import CATEGORY as CATEGORY_COLUMN
from app.location.source_columns import CLOSED_ON as CLOSED_ON_COLUMN
from app.location.source_columns import (
    FLOOR_COLUMN_BASEMENT,
    FLOOR_COLUMN_GROUND,
    JIBUN_ADDR,
    MGMT_NO,
    ROAD_ADDR,
    SOURCE_UPDATED_AT,
)
from app.location.source_columns import JURISDICTION as JURISDICTION_COLUMN
from app.location.source_columns import NAME as NAME_COLUMN
from app.location.source_columns import OPENED_ON as OPENED_ON_COLUMN
from app.location.source_columns import SOURCE_COLUMNS as SOURCE_COLUMNS
from app.location.source_columns import STATUS as STATUS_COLUMN
from app.location.source_columns import X as X_COLUMN
from app.location.source_columns import Y as Y_COLUMN

# 2026.12.1 (T-131): 날짜 자리표시 값, 등록취소·전출 영업상태(기준율 그룹 밖 종류만),
# 등록취소의 끝 날짜, 원천 층 컬럼(`floor_columns`)을 더했다.
# 식품 3종에 닿는 것은 자리표시 날짜뿐이다 — docs/03 D1.1
# 2026.12.2 (T-138): 옛 지번 표기(시도·구 없음 → 관할 코드의 구, 띄어쓰기 없음, `서울시`·`서울`)와
# 그 표기의 서울 행 판정(docs/10 §1.1·§2.1). 식품 3종(2026-12-03 파일)은 값이 바뀌지 않는다
# 2026.12.3 (T-139): 서울 밖 시도 이름을 붙여 쓴 지번(`경기도고양시…동 123-4`)은 옛 표기 예외로
# 서울 행이 되지 않고 옛 표기로 읽지 않는다(docs/10 §1.1·§2.1). 지금 원천 파일 10개에 그런 행이
# 없어 식품 3종·새 종류 모두 값이 바뀌지 않는다
# 2026.12.4 (T-111): 폐업 처리 급증일을 셈 묶음(기준율 그룹, 그룹 없는 종류는
# `display_only`)마다 센다(docs/10 §5). 등록표 `mgmt_no_with_jurisdiction` 종류의 내부 키
# `{개방자치단체코드}-{관리번호}`(docs/03 D1.1). 식품 3종만 있으면 값이 바뀌지 않는다
# (골든 `test_food3_normalize_golden`)
PARSE_VERSION = "2026.12.4"

LICENSE_TYPE = "license_type"
SNAPSHOT_ID = "snapshot_id"

# docs/03 D1 영업상태 매핑. 표에 없는 값은 DV5 실패
STATUS_MAP = {"영업/정상": "open", "폐업": "closed", "휴업": "suspended"}
# 식품 3종 밖 종류에서 실측한 값 (T-131, 2026-12-06 사용자 결정 — docs/03 D1.1).
# 둘 다 `other`로 두고 폐업으로 세지 않는다. 원문은 `status_raw`에 남는다
CANCELLED = "취소/말소/만료/정지/중지"
TRANSFERRED = "제외/삭제/전출"
OTHER_STATUS_MAP = {CANCELLED: "other", TRANSFERRED: "other"}
# 두 값의 화면 이름 (docs/03 D1.1 표, 2026-12-06 사용자 결정). API 기록의 `status_label`(T-111)
OTHER_STATUS_LABELS = {CANCELLED: "등록취소", TRANSFERRED: "전출"}
# 원천이 날짜를 모를 때 넣은 자리표시 값(T-131 실측, docs/03 D1.1). 날짜로 쓰지 않는다(ADR-003)
PLACEHOLDER_DATES = frozenset({date(1900, 1, 1)})
FLOOR_FROM_COLUMNS = "floor_columns"  # `floor_source` 값 (docs/10 §3.1)
# docs/10 §1.1 고정된 자리가 없는 업태는 종류마다 등록표(`license_kinds.toml`)에 둔다 (T-130)

FLOOR_RATIO_FROM = date(2005, 1, 1)  # DV7: 2005년 이후 개업
# DV8 서울 경계 상자 (docs/50 §2). 2026-10 세 파일의 변환 좌표 실측 범위(위도 37.4304~37.6921,
# 경도 126.7795~127.1827)를 감싸는 상자. 좌표계 오류(수십 km 이상 이동)를 잡는 용도라 행정 경계와
# 같을 필요가 없다
SEOUL_LAT = (37.40, 37.72)
SEOUL_LNG = (126.73, 127.27)
_AREA_MAX = Decimal("99999999.99")  # NUMERIC(10,2)
_SIGUNGU = re.compile(rf"^{SIDO}\s+(\S+구)")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

PNU_FAILURE_PREFIX = "pnu_"


@dataclass
class TypeStats:
    """인허가 종류 하나(스냅샷 하나)의 집계. DV 판정은 `validation` 모듈."""

    input_rows: int = 0
    duplicate_mgmt_no: int = 0
    non_seoul_excluded: int = 0
    seoul_rows: int = 0  # 서울 필터를 통과한 행 (PNU 실패율의 분모)
    opened_on_parsed: int = 0
    date_inversion: int = 0
    records: int = 0  # license_record에 들어가는 행
    status_counts: dict[str, int] = field(default_factory=dict)
    unknown_status: dict[str, int] = field(default_factory=dict)
    category_counts: dict[str, int] = field(default_factory=dict)
    pnu_failed: int = 0
    pnu_failures: dict[str, int] = field(default_factory=dict)
    pnu_abolished_only: int = 0
    since_2005: int = 0
    since_2005_with_floor: int = 0
    with_coords: int = 0
    coords_outside: int = 0
    closed: int = 0
    closed_without_date: int = 0
    no_fixed_place: int = 0
    floor_conflict: int = 0
    ho_conflict: int = 0
    surge_records: int = 0
    floor_from_columns: int = 0  # 주소에 층이 없어 원천 층 컬럼으로 정한 기록 (docs/10 §3.1)
    jibun_legacy: int = 0  # 서울 행 중 옛 표기 규칙으로 지번을 읽은 행 (docs/10 §2.1)
    jibun_sigungu_filled: int = 0  # 그중 주소에 구가 없어 관할 코드의 구를 쓴 행


@dataclass(frozen=True)
class SurgeCount:
    """셈 묶음 하나에서 탐지한 급증일 수 (DV9)."""

    cells: int  # (관할, 날짜)
    dates: int  # 서로 다른 날짜


@dataclass(frozen=True)
class Normalized:
    records: pd.DataFrame  # `RECORD_COLUMNS`
    surge_days: pd.DataFrame  # `SURGE_COLUMNS` — 모든 셈 묶음을 이은 것
    stats: dict[str, TypeStats]  # license_type →
    surge_cells: int  # 모든 셈 묶음의 (관할, 날짜) 수
    surge_dates: int  # 모든 셈 묶음에서 서로 다른 날짜 수
    # 셈 묶음(docs/10 §5) → 그 묶음의 급증일(`SURGE_COLUMNS`). 정규화 입력에 그 묶음의 종류가 있으면
    # 급증일이 없어도 빈 표로 있다
    surge_by_group: dict[str, pd.DataFrame] = field(default_factory=dict)
    count_groups: dict[str, str] = field(default_factory=dict)  # license_type → 셈 묶음

    def surge_count(self, license_type: str) -> SurgeCount:
        """그 종류의 셈 묶음에서 탐지한 급증일 수 (스냅샷마다 적는 DV9)."""
        days = self.surge_by_group.get(self.count_groups.get(license_type, ""))
        if days is None:
            return SurgeCount(0, 0)
        return SurgeCount(len(days), int(days["closed_on"].nunique()))


RECORD_COLUMNS = (
    "license_type",
    "mgmt_no",
    "jurisdiction_code",
    "name",
    "biz_category",
    "status",
    "status_raw",
    "opened_on",
    "closed_on",
    "area_m2",
    "jibun_addr",
    "road_addr",
    "pnu",
    "sigungu_code",
    "floor",
    "floor_source",
    "ho_list",
    "geom_ewkt",
    "bulk_closure",
    "no_fixed_place",
    "source_updated_at",
    "last_snapshot_id",
)
SURGE_COLUMNS = ("jurisdiction_code", "closed_on", "jurisdiction_label", "closure_count", "median")


def parse_date(value: str) -> date | None:
    """`YYYY-MM-DD` → 날짜. 비었거나 형식이 다르거나 없는 날짜면 `None`."""
    text = value.strip()
    if not _DATE.fullmatch(text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def parse_record_date(value: str) -> date | None:
    """정규화에 쓰는 날짜: `parse_date`에 더해 자리표시 값(`PLACEHOLDER_DATES`)도 `None`.

    `parse_date`는 W0 재현(docs/50 §3)이 그대로 쓰므로 바꾸지 않는다.
    """
    parsed = parse_date(value)
    return None if parsed in PLACEHOLDER_DATES else parsed


def status_map(kind: LicenseKind | None) -> Mapping[str, str]:
    """종류가 받는 영업상태 값 → `status` (docs/03 D1.1).

    기준율 그룹 종류(지금 `food3`)는 사전 등록 때의 세 값만 받는다 — 등록취소·전출이 나오면
    DV5로 멈추고 사람이 정한다(기준율 정의가 `other`를 다루지 않는다). 그룹 밖 종류는 두 값을
    더 받는다. 등록표에 없는 종류도 세 값만.
    """
    if kind is None or kind.base_rate_group is not None:
        return STATUS_MAP
    return STATUS_MAP | OTHER_STATUS_MAP


def _status_maps(codes: Iterable[str], current: Registry) -> dict[str, Mapping[str, str]]:
    kinds = {kind.code: kind for kind in current.kinds}
    return {code: status_map(kinds.get(code)) for code in codes}


def _record_keys(raw: pd.DataFrame, current: Registry) -> pd.DataFrame:
    """내부 키 `mgmt_no` (docs/03 D1.1, T-111): 등록표 `mgmt_no_with_jurisdiction`인 종류는
    `{개방자치단체코드}-{관리번호}`. 해당 종류가 없으면 입력을 그대로 돌려준다(복사하지 않는다)."""
    kinds = {kind.code: kind for kind in current.kinds if kind.mgmt_no_with_jurisdiction}
    keyed = raw[LICENSE_TYPE].isin(list(kinds))
    if not keyed.any():
        return raw
    raw = raw.copy()
    raw.loc[keyed, MGMT_NO] = [
        kinds[str(code)].record_key(str(jurisdiction), str(number))
        for code, jurisdiction, number in zip(
            raw.loc[keyed, LICENSE_TYPE],
            raw.loc[keyed, JURISDICTION_COLUMN],
            raw.loc[keyed, MGMT_NO],
            strict=True,
        )
    ]
    return raw


def _optional(frame: pd.DataFrame, column: str) -> "pd.Series[str]":
    """정규화 입력에 없을 수 있는 컬럼(`인허가취소일자`, 층 컬럼). 없으면 빈 값."""
    if column in frame.columns:
        return frame[column].fillna("").astype(str)
    return pd.Series("", index=frame.index, dtype=object)


def parse_area(value: str) -> Decimal | None:
    """`소재지면적` → ㎡ (소수 둘째 자리). 비었거나 숫자가 아니거나 음수·범위 밖이면 `None`."""
    try:
        area = Decimal(value.strip().replace(",", ""))
    except InvalidOperation:
        return None
    if not area.is_finite() or area < 0:
        return None
    area = area.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return area if area <= _AREA_MAX else None


def _float(values: "pd.Series[str]") -> npt.NDArray[np.float64]:
    return np.asarray(pd.to_numeric(values.str.strip(), errors="coerce"), dtype=np.float64)


def _tally(stats: dict[str, TypeStats], flags: pd.DataFrame, kinds: "pd.Series[str]") -> None:
    """종류별로 `flags`의 참인 행 수를 세어 같은 이름의 `TypeStats` 필드에 넣는다."""
    for license_type, stat in stats.items():
        selected = flags[(kinds == license_type).to_numpy()]
        for column in flags.columns:
            setattr(stat, str(column), int(selected[column].sum()))


def _blank_to_none(values: "pd.Series[str]") -> "pd.Series[str]":
    stripped = values.str.strip()
    return stripped.where(stripped != "", None)


def _sigungu_label(frame: pd.DataFrame) -> "pd.Series[str]":
    """관할 코드 → 그 관할 기록의 주소에 가장 많이 나온 시군구 이름 (docs/10 §5)."""
    name = frame[JIBUN_ADDR].str.extract(_SIGUNGU)[0]
    name = name.fillna(frame[ROAD_ADDR].str.extract(_SIGUNGU)[0])
    counts = (
        pd.DataFrame({JURISDICTION: frame[JURISDICTION_COLUMN].str.strip(), "name": name})
        .dropna()
        .value_counts()
        .reset_index(name="n")
        .sort_values(["n", "name"], ascending=[False, True], kind="stable")
    )
    return counts.drop_duplicates(JURISDICTION).set_index(JURISDICTION)["name"]


def seoul_mask(frame: pd.DataFrame) -> "pd.Series[bool]":
    """서울 행 (docs/10 §1.1). 대부분은 `서울특별시` 접두로 정하고, 나머지 중 도로명주소가 빈
    행만 옛 표기 규칙(`is_seoul_address`)으로 한 행씩 본다(서울 밖 후보는 파일마다 수천 행 이하).
    """
    seoul = frame[JIBUN_ADDR].str.startswith(SIDO) | frame[ROAD_ADDR].str.startswith(SIDO)
    rest = ~seoul & (frame[ROAD_ADDR].str.strip() == "")
    if rest.any():
        legacy = [
            is_seoul_address(jibun, "", jurisdiction_sigungu(code))
            for jibun, code in zip(
                frame.loc[rest, JIBUN_ADDR], frame.loc[rest, JURISDICTION_COLUMN], strict=True
            )
        ]
        seoul.loc[rest] = np.asarray(legacy, dtype=bool)
    return seoul.astype(bool)


def _no_fixed_place(
    kind: "pd.Series[str]", category: "pd.Series[str]", rules: Mapping[str, frozenset[str]]
) -> "pd.Series[bool]":
    """종류별 등록표 업태에 맞는 기록. 등록표에 업태가 없는 종류는 모두 거짓."""
    flags = pd.Series(False, index=category.index)
    for code, categories in rules.items():
        if categories:
            flags |= (kind == code) & category.isin(categories)
    return flags


def normalize(
    raw: pd.DataFrame,
    index: LegalDongIndex,
    no_fixed_place: Mapping[str, frozenset[str]] | None = None,
    statuses: Mapping[str, Mapping[str, str]] | None = None,
    *,
    kinds: Registry | None = None,
    count_groups: Mapping[str, str] | None = None,
) -> Normalized:
    """`raw`: `SOURCE_COLUMNS` + `license_type` + `snapshot_id`, 값은 모두 원문 문자열.

    선택 컬럼 `인허가취소일자`·`FLOOR_COLUMN_GROUND`·`FLOOR_COLUMN_BASEMENT`는 있으면 읽고
    없으면 빈 값으로 본다(종류별 파일 → 이 모양: `app/location/ingest/kind_format.py`, T-131).
    `관리번호`는 원문 그대로 받고, 내부 키는 등록표로 만든다(`LicenseKind.record_key`, T-111).
    `no_fixed_place`: 종류 → 고정된 자리가 없는 업태. 없으면 등록표 값(docs/10 §1.1).
    `statuses`: 종류 → 받는 영업상태 값(`status_map`). 없으면 등록표로 정한다.
    `kinds`: 업종 등록표. 없으면 저장소 등록표.
    `count_groups`: 종류 → 셈 묶음(docs/10 §5). 없으면 등록표(`Registry.count_group`).
    """
    current = registry() if kinds is None else kinds
    fixed_rules = current.no_fixed_place() if no_fixed_place is None else no_fixed_place
    stats = {str(kind): TypeStats() for kind in raw[LICENSE_TYPE].unique()}
    status_rules = _status_maps(stats, current) if statuses is None else statuses
    groups = current.count_groups(stats) if count_groups is None else dict(count_groups)
    raw = _record_keys(raw.reset_index(drop=True), current)
    for license_type, stat in stats.items():
        group = raw[raw[LICENSE_TYPE] == license_type]
        stat.input_rows = len(group)
        stat.duplicate_mgmt_no = int(group[MGMT_NO].duplicated().sum())
        status_counts = group[STATUS_COLUMN].str.strip().value_counts()
        stat.status_counts = {str(k): int(v) for k, v in status_counts.to_dict().items()}
        known = status_rules.get(license_type, STATUS_MAP)
        stat.unknown_status = {k: v for k, v in stat.status_counts.items() if k not in known}
        category_counts = group[CATEGORY_COLUMN].str.strip().value_counts()
        stat.category_counts = {str(k): int(v) for k, v in category_counts.to_dict().items()}

    # ---- 서울 밖 주소 행 제외 (docs/10 §1.1)
    seoul = seoul_mask(raw)
    _tally(stats, pd.DataFrame({"non_seoul_excluded": ~seoul}), raw[LICENSE_TYPE])
    frame = raw[seoul].reset_index(drop=True)
    kind = frame[LICENSE_TYPE]

    opened = frame[OPENED_ON_COLUMN].map(parse_record_date)
    closed_on = frame[CLOSED_ON_COLUMN].map(parse_record_date)
    status_raw = frame[STATUS_COLUMN].str.strip()
    status = pd.Series(np.nan, index=frame.index, dtype=object)
    for license_type in stats:
        selected = kind == license_type
        status[selected] = status_raw[selected].map(status_rules.get(license_type, STATUS_MAP))
    # 등록취소의 끝 날짜: 폐업일자, 없으면 인허가취소일자, 둘 다 없으면 모른다
    # (2026-12-06 사용자 결정). 통계는 `status = 'closed'`만 세므로 이 날짜는 화면의 끝 날짜에만
    # 쓰인다(docs/03 D1.1)
    cancelled_on = _optional(frame, CANCELLED_ON_COLUMN).map(parse_record_date)
    use_cancelled = (status_raw == CANCELLED) & (status == "other") & closed_on.isna()
    closed_on = closed_on.where(~use_cancelled, cancelled_on)
    category = frame[CATEGORY_COLUMN].str.strip()

    # ---- 주소 → PNU·층·호
    pnus: list[str | None] = []
    floors: list[str | None] = []
    floor_sources: list[str | None] = []
    hos: list[list[str]] = []
    pnu_failure: list[str | None] = []
    abolished_only: list[bool] = []
    legacy: list[bool] = []
    filled: list[bool] = []
    floor_conflict: list[bool] = []
    ho_conflict: list[bool] = []
    for jibun, road, code, ground, basement in zip(
        frame[JIBUN_ADDR],
        frame[ROAD_ADDR],
        frame[JURISDICTION_COLUMN],
        _optional(frame, FLOOR_COLUMN_GROUND),
        _optional(frame, FLOOR_COLUMN_BASEMENT),
        strict=True,
    ):
        # 주소에 구가 없을 때만 관할 코드의 구를 쓴다 (docs/10 §2.1 옛 표기)
        parts = parse_jibun(jibun, jurisdiction_sigungu(code))
        failure: str | None = None
        pnu: str | None = None
        only_abolished = False
        if parts is None:
            failure = "regex_mismatch"
        else:
            found = index.lookup(parts.full_name)
            if found.code is None:
                failure = found.failure
            else:
                suffix = f"{'2' if parts.is_san else '1'}{parts.main:04d}{parts.sub:04d}"
                pnu = found.code + suffix
                only_abolished = found.abolished_only
        tail = None if parts is None else parts.tail
        detail = road_detail(road)
        floor = parse_floor(tail, detail)
        ho = parse_ho(tail, detail)
        pnus.append(pnu)
        pnu_failure.append(failure)
        abolished_only.append(only_abolished)
        legacy.append(parts is not None and parts.legacy)
        filled.append(parts is not None and parts.sigungu_filled)
        # 주소에서 층을 읽지 못했을 때만 원천 층 컬럼 (docs/10 §3.1).
        # 층 컬럼이 없는 종류는 빈 값이다
        from_columns = None if floor.floor is not None else floor_from_columns(ground, basement)
        floors.append(floor.floor if from_columns is None else from_columns)
        floor_sources.append(floor.source if from_columns is None else FLOOR_FROM_COLUMNS)
        floor_conflict.append(floor.conflict)
        hos.append(ho.ho_list)
        ho_conflict.append(ho.conflict)

    # ---- 좌표
    lat, lng = to_wgs84_arrays(_float(frame[X_COLUMN]), _float(frame[Y_COLUMN]))
    has_coords = np.isfinite(lat)
    outside = has_coords & ~(
        (lat >= SEOUL_LAT[0])
        & (lat <= SEOUL_LAT[1])
        & (lng >= SEOUL_LNG[0])
        & (lng <= SEOUL_LNG[1])
    )
    geom = [
        f"SRID=4326;POINT({x:.7f} {y:.7f})" if ok else None
        for ok, x, y in zip(has_coords, lng, lat, strict=True)
    ]

    records = pd.DataFrame(
        {
            "license_type": kind,
            "mgmt_no": frame[MGMT_NO],
            "jurisdiction_code": frame[JURISDICTION_COLUMN].str.strip(),
            "name": frame[NAME_COLUMN].str.strip(),
            "biz_category": category.where(category != "", None),
            "status": status,
            "status_raw": status_raw,
            "opened_on": opened,
            "closed_on": closed_on,
            "area_m2": frame[AREA_COLUMN].map(parse_area),
            "jibun_addr": _blank_to_none(frame[JIBUN_ADDR]),
            "road_addr": _blank_to_none(frame[ROAD_ADDR]),
            "pnu": pnus,
            "sigungu_code": [None if pnu is None else pnu[:5] for pnu in pnus],
            "floor": floors,
            "floor_source": floor_sources,
            "ho_list": hos,
            "geom_ewkt": geom,
            "bulk_closure": False,
            "no_fixed_place": _no_fixed_place(kind, category, fixed_rules),
            "source_updated_at": frame[SOURCE_UPDATED_AT].str.strip(),
            "last_snapshot_id": frame[SNAPSHOT_ID],
        }
    )
    inversion = pd.Series(
        [c is not None and o is not None and c < o for o, c in zip(opened, closed_on, strict=True)]
    )
    is_closed = status == "closed"
    since_2005 = pd.Series([o is not None and o >= FLOOR_RATIO_FROM for o in opened])
    has_floor = records["floor"].notna()
    checks = pd.DataFrame(
        {
            "seoul_rows": True,
            "opened_on_parsed": opened.notna(),
            "date_inversion": inversion,
            "pnu_failed": pd.Series(pnu_failure).notna(),
            "pnu_abolished_only": abolished_only,
            "jibun_legacy": legacy,
            "jibun_sigungu_filled": filled,
            "since_2005": since_2005,
            "since_2005_with_floor": since_2005 & has_floor,
            "with_coords": has_coords,
            "coords_outside": outside,
            "closed": is_closed,
            "closed_without_date": is_closed & closed_on.isna(),
            "floor_from_columns": records["floor_source"] == FLOOR_FROM_COLUMNS,
        }
    )
    _tally(stats, checks, kind)
    reasons = pd.DataFrame({LICENSE_TYPE: kind, "reason": pnu_failure}).dropna()
    for license_type, stat in stats.items():
        counts = reasons.loc[reasons[LICENSE_TYPE] == license_type, "reason"].value_counts()
        stat.pnu_failures = {str(k): int(v) for k, v in counts.to_dict().items()}

    # ---- DV4 격리: 날짜가 역전된 행은 넣지 않는다 (테이블 CHECK와 같다)
    keep = ~inversion
    records = records[keep].reset_index(drop=True)
    kept = pd.DataFrame(
        {
            "records": True,
            "no_fixed_place": records["no_fixed_place"],
            "floor_conflict": pd.Series(floor_conflict)[keep].reset_index(drop=True),
            "ho_conflict": pd.Series(ho_conflict)[keep].reset_index(drop=True),
        }
    )

    # ---- 폐업 처리 급증일 (docs/10 §5): 셈 묶음(기준율 그룹, 그룹 없는 종류는 한 묶음)마다 합산
    closures = pd.DataFrame(
        {
            JURISDICTION: records["jurisdiction_code"],
            CLOSED_ON: records["closed_on"].where(records["status"] == "closed", None),
        }
    )
    record_group = records["license_type"].map(groups).fillna("")
    frame_group = kind.map(groups).fillna("")
    bulk = pd.Series(False, index=records.index)
    surge_by_group: dict[str, pd.DataFrame] = {}
    for count_group in sorted({groups.get(code, "") for code in stats}):
        in_group = (record_group == count_group).to_numpy()
        days = detect_bulk_days(closures[in_group])
        bulk[in_group] = flag_bulk_closure(closures[in_group], days).to_numpy()
        # 관할 이름도 그 셈 묶음의 기록 주소로 정한다
        labels = _sigungu_label(frame[(frame_group == count_group).to_numpy()])
        surge_by_group[count_group] = _surge_frame(days, labels)
    records["bulk_closure"] = bulk.to_numpy()
    kept["surge_records"] = records["bulk_closure"]
    _tally(stats, kept, records["license_type"])

    surge_days = pd.concat(
        [surge_by_group[group] for group in sorted(surge_by_group)]
        or [_surge_frame(detect_bulk_days(closures.iloc[:0]), pd.Series(dtype=object))],
        ignore_index=True,
    )
    # 빈 값은 열 종류와 상관없이 `None`으로 통일한다 (DB의 NULL)
    records = records.astype(object).where(records.notna(), None)
    return Normalized(
        records=records,
        surge_days=surge_days,
        stats=stats,
        surge_cells=len(surge_days),
        surge_dates=int(surge_days["closed_on"].nunique()),
        surge_by_group=surge_by_group,
        count_groups={code: groups.get(code, "") for code in stats},
    )


def _surge_frame(days: pd.DataFrame, labels: "pd.Series[str]") -> pd.DataFrame:
    """탐지한 (관할, 날짜) → `SURGE_COLUMNS` 표."""
    surge = pd.DataFrame(
        {
            "jurisdiction_code": days[JURISDICTION],
            "closed_on": days[CLOSED_ON],
            "jurisdiction_label": days[JURISDICTION].map(labels).astype(object),
            "closure_count": days[COUNT].astype(int),
            "median": days[MEDIAN].astype(float),
        }
    )
    surge["jurisdiction_label"] = surge["jurisdiction_label"].where(
        surge["jurisdiction_label"].notna(), None
    )
    return surge
