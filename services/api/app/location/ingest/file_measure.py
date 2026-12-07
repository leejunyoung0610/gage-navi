"""인허가 원천 파일 형식 실측 (T-131, docs/03 D1.1, data/README.md).

파일 하나를 그 종류의 형식(등록표)으로 읽어 형식·값 분포를 재고, `normalize()`와 데이터 검증
(DV1~DV10, docs/50 §2)을 그 파일만으로 돌린 결과를 함께 낸다. DB를 쓰지 않는다 — 적재 전에
파일만 재는 도구다(새 종류를 더하는 순서: docs/runbooks/add-license-kind.md). 리포트 파일은
`jobs.measure_license_files`가 쓴다.

원문 값(업소 이름·주소·전화번호)은 리포트에 넣지 않는다. 값 분포와 건수만 쓴다.
"""

import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from app.address.jurisdiction import jurisdiction_sigungu
from app.address.pnu import FAIL_DONG_NOT_FOUND, LegalDongIndex, is_seoul_address, parse_jibun
from app.location.ingest.kind_format import column_plan, read_header, to_frame
from app.location.ingest.license_file import inspect_file, iter_rows, parse_source_time
from app.location.kinds import LicenseKind, Registry
from app.location.normalize.floor_parser import floor_from_columns, parse_floor, road_detail
from app.location.normalize.records import (
    CANCELLED,
    FLOOR_RATIO_FROM,
    LICENSE_TYPE,
    PARSE_VERSION,
    PLACEHOLDER_DATES,
    RECORD_COLUMNS,
    SEOUL_LAT,
    SEOUL_LNG,
    normalize,
    parse_date,
    parse_record_date,
    seoul_mask,
    status_map,
)
from app.location.normalize.validation import FAIL, build_validation
from app.location.source_columns import (
    AREA,
    CANCELLED_ON,
    CATEGORY,
    CLOSED_ON,
    FLOOR_COLUMN_BASEMENT,
    FLOOR_COLUMN_GROUND,
    JIBUN_ADDR,
    JURISDICTION,
    MGMT_NO,
    OPENED_ON,
    ROAD_ADDR,
    SOURCE_UPDATED_AT,
    STATUS,
)

DETAIL_STATUS = "상세영업상태명"  # 정규화에 쓰지 않는다. 실측 표에만 (docs/03 D1.1)
NOT_MEASURED = "not_measured"  # 법정동 파일 없이 잰 DV6
UNREGISTERED = "unregistered"
_POINT = re.compile(r"POINT\(([-\d.]+) ([-\d.]+)\)")
_ADDRESS_SOURCES = ("jibun_tail", "road_detail")
_TOP = 5
# PNU 실패의 남은 모양 (docs/10 §2.1 "남은 것"). 리포트 분류용 — 정규화에는 쓰지 않는다
FORM_EMPTY = "지번주소 빈 값"
FORM_NO_NUMBER = "동 이름 뒤에 읽을 번지가 없음(번지 없음·5자리 번지 등)"
FORM_OTHER_SHAPE = "그 밖의 모양"
FORM_ADMIN_DONG = "이름이 `…N동`·`…본동`(행정동 모양)"
FORM_OTHER_NAME = "그 밖의 이름(번호 없는 행정동·도로명 등)"
_ADMIN_DONG = re.compile(r".*(?:\d|본)동")
# 부번 없이 PNU를 만들었고 꼬리가 `번지 N호`로 시작 — 옛 표기의 부번일 수 있다
# (docs/10 §2.1 "남은 것"). `45-6 번지101호`처럼 부번이 적혀 있으면 세지 않는다
_BUNJI_HO = re.compile(r"번지\s*\d+\s*호")


@dataclass(frozen=True)
class Share:
    part: int
    whole: int

    def percent(self) -> str:
        if self.whole == 0:
            return "—"
        return f"{100 * self.part / self.whole:.1f}%"

    def text(self) -> str:
        return f"{self.percent()} ({self.part:,} / {self.whole:,})"


@dataclass(frozen=True)
class ColumnFloor:
    """원천 층 컬럼(docs/10 §3.1)과 주소에서 읽은 층의 비교 — 서울 행 기준."""

    from_columns: Share  # 층 컬럼으로 층이 나오는 행
    both: int  # 주소와 층 컬럼 둘 다 층이 있는 행
    agree: Share  # 그중 같은 층
    fills: int  # 주소에는 층이 없고 층 컬럼에는 있는 행


@dataclass(frozen=True)
class PnuBreakdown:
    """서울 행의 PNU 결과를 모양별로 (법정동 파일로 잰 때만)."""

    failed: Share  # DV6: 실패 / 서울 행
    reasons: tuple[tuple[str, int], ...]  # 실패 사유 → 행
    forms: tuple[tuple[str, str, int], ...]  # (사유, 모양, 행)
    bunji_ho: int  # 부번 없이 PNU를 만들었고 꼬리가 `번지 N호`로 시작하는 행


@dataclass(frozen=True)
class FileMeasure:
    file_name: str
    size_bytes: int
    sha256: str
    encoding: str
    header: tuple[str, ...]
    kind: LicenseKind
    registered: bool
    rows: int
    seoul_rows: int
    non_seoul_prefixes: tuple[tuple[str, int], ...]  # 서울로 시작하지 않는 지번주소의 첫 낱말
    statuses: tuple[tuple[str, str, int], ...]  # (영업상태명, 상세영업상태명, 행)
    status_targets: Mapping[str, str]  # 이 종류가 받는 영업상태 → status
    opened_range: tuple[date | None, date | None]  # 자리표시 날짜 뺀 인허가일자 최솟값·최댓값
    opened_unparsed: int  # 비었거나 형식이 다른 인허가일자 (자리표시 제외)
    placeholder_dates: tuple[tuple[str, int], ...]  # 날짜 컬럼 → 자리표시 값 행 수
    jibun_present: Share
    road_present: Share
    jibun_parsed: Share  # 서울 행 중 지번 정규식(docs/10 §2.1, 옛 표기 포함)으로 읽은 행
    jibun_legacy: int  # 그중 옛 표기 규칙으로 읽은 행
    jibun_sigungu_filled: int  # 그중 구를 관할 코드로 채운 행
    pnu: PnuBreakdown | None  # 법정동 파일 없이 재면 None
    floor_address: Share  # 기록 중 주소에서 층을 읽은 것
    floor_address_2005: Share
    floor_any: Share  # 층 컬럼 포함
    floor_any_2005: Share
    ho: Share
    column_floor: ColumnFloor | None
    coords: Share
    lat_range: tuple[float, float] | None
    lng_range: tuple[float, float] | None
    coords_outside: Share  # DV8 경계 상자 밖
    source_updated_max: datetime | None
    area_column: str | None
    category_column: str | None
    cancelled_column: str | None
    cancelled_filled: int
    cancelled_end: tuple[int, int, int]  # 등록취소 기록의 끝 날짜: 폐업일자 / 인허가취소일자 / 모름
    duplicate_mgmt_rows: int  # 관리번호가 파일 안에서 두 번 이상 나오는 행
    duplicate_key_rows: int  # (개방자치단체코드, 관리번호)가 두 번 이상 나오는 행
    surge_cells: int  # 이 파일만으로 탐지한 폐업 처리 급증 (관할, 날짜)
    validation: Mapping[str, Any]  # `build_validation` (직전 값 없음)
    pnu_measured: bool


def kind_for_file(path: Path, registry: Registry) -> LicenseKind | None:
    """`<분류>_<원천 이름>_<시도>.csv` → 등록표 종류. 이름이 맞는 종류가 없으면 `None`."""
    parts = path.stem.split("_")
    name = "_".join(parts[1:-1]) if len(parts) >= 3 else path.stem
    return next((kind for kind in registry.kinds if kind.name == name), None)


def unregistered_kind(path: Path) -> LicenseKind:
    """등록표에 없는 종류의 파일을 식품 3종 형식으로 읽기 위한 가짜 종류(측정 전용)."""
    parts = path.stem.split("_")
    name = "_".join(parts[1:-1]) if len(parts) >= 3 else path.stem
    return LicenseKind(
        code=UNREGISTERED,
        name=name,
        label=name,
        dataset=None,
        group=UNREGISTERED,
        base_rate_group=None,
        no_fixed_place_categories=frozenset(),
        active=False,
    )


def _status_pairs(path: Path, encoding: str) -> tuple[tuple[str, str, int], ...]:
    pairs = Counter(
        (row[STATUS].strip(), row.get(DETAIL_STATUS, "").strip())
        for row in iter_rows(path, encoding)
    )
    return tuple(
        (status, detail, count)
        for (status, detail), count in sorted(pairs.items(), key=lambda item: (-item[1], item[0]))
    )


def _range(values: Iterable[float]) -> tuple[float, float] | None:
    numbers = list(values)
    return (min(numbers), max(numbers)) if numbers else None


def _column_floor(seoul: pd.DataFrame) -> ColumnFloor:
    both = agree = fills = present = 0
    for jibun, road, code, ground, basement in zip(
        seoul[JIBUN_ADDR],
        seoul[ROAD_ADDR],
        seoul[JURISDICTION],
        seoul[FLOOR_COLUMN_GROUND],
        seoul[FLOOR_COLUMN_BASEMENT],
        strict=True,
    ):
        parts = parse_jibun(jibun, jurisdiction_sigungu(code))
        address = parse_floor(None if parts is None else parts.tail, road_detail(road)).floor
        columns = floor_from_columns(ground, basement)
        if columns is None:
            continue
        present += 1
        if address is None:
            fills += 1
        else:
            both += 1
            agree += address == columns
    return ColumnFloor(
        from_columns=Share(present, len(seoul)), both=both, agree=Share(agree, both), fills=fills
    )


def _pnu_breakdown(seoul: pd.DataFrame, index: LegalDongIndex) -> PnuBreakdown:
    """서울 행마다 PNU를 다시 만들어 실패를 모양별로 나눈다(정규화와 같은 함수)."""
    reasons: Counter[str] = Counter()
    forms: Counter[tuple[str, str]] = Counter()
    bunji_ho = 0
    for jibun, code in zip(seoul[JIBUN_ADDR], seoul[JURISDICTION], strict=True):
        fallback = jurisdiction_sigungu(code)
        parts = parse_jibun(jibun, fallback)
        if parts is None:
            reasons["regex_mismatch"] += 1
            if not jibun.strip():
                form = FORM_EMPTY
            elif is_seoul_address(jibun, "", fallback):
                form = FORM_NO_NUMBER
            else:
                form = FORM_OTHER_SHAPE
            forms["regex_mismatch", form] += 1
            continue
        found = index.lookup(parts.full_name)
        if found.failure is None:
            bunji_ho += parts.sub == 0 and _BUNJI_HO.match(parts.tail) is not None
            continue
        reasons[found.failure] += 1
        if found.failure == FAIL_DONG_NOT_FOUND:
            form = FORM_ADMIN_DONG if _ADMIN_DONG.fullmatch(parts.dong) else FORM_OTHER_NAME
            forms[found.failure, form] += 1
        else:
            forms[found.failure, found.failure] += 1
    return PnuBreakdown(
        failed=Share(sum(reasons.values()), len(seoul)),
        reasons=tuple(sorted(reasons.items(), key=lambda item: (-item[1], item[0]))),
        forms=tuple(
            (reason, form, count)
            for (reason, form), count in sorted(forms.items(), key=lambda item: (-item[1], item[0]))
        ),
        bunji_ho=bunji_ho,
    )


def measure_file(
    path: Path,
    kind: LicenseKind,
    *,
    registered: bool,
    index: LegalDongIndex | None = None,
) -> FileMeasure:
    """파일 하나를 잰다. `index`가 없으면 PNU(DV6)는 지번 정규식 단계까지만 잰다."""
    info = inspect_file(path)
    header = tuple(read_header(path, info.encoding))
    plan = column_plan(header, kind)
    frame = to_frame(iter_rows(path, info.encoding), plan, kind.code)
    targets = status_map(kind)
    result = normalize(
        frame,
        index if index is not None else LegalDongIndex({}, {}),
        no_fixed_place={kind.code: kind.no_fixed_place_categories},
        statuses={kind.code: targets},
    )
    stat = result.stats.get(kind.code)
    if stat is None:  # 빈 파일
        raise ValueError(f"{path.name}: 행이 없습니다")
    surge = result.surge_count(kind.code)
    validation: dict[str, Any] = build_validation(stat, None, surge.cells, surge.dates)
    if index is None:
        validation["checks"]["DV6"]["result"] = NOT_MEASURED
        validation["failed"] = [name for name in validation["failed"] if name != "DV6"]
        validation["passed"] = not validation["failed"]

    records = result.records
    in_seoul = seoul_mask(frame)  # 정규화와 같은 정의 (docs/10 §1.1)
    seoul = frame[in_seoul]
    prefixes = Counter(
        (jibun.split() or ["(빈 값)"])[0] for jibun in frame.loc[~in_seoul, JIBUN_ADDR]
    )

    opened_raw = frame[OPENED_ON].map(parse_date)
    opened = [value for value in frame[OPENED_ON].map(parse_record_date) if value is not None]
    placeholders: list[tuple[str, int]] = []
    for column in (OPENED_ON, CLOSED_ON, CANCELLED_ON):
        hits = int(frame[column].map(parse_date).isin(PLACEHOLDER_DATES).sum())
        if hits:
            placeholders.append((column, hits))

    since_2005 = records["opened_on"].map(
        lambda value: value is not None and value >= FLOOR_RATIO_FROM
    )
    address_floor = records["floor_source"].isin(_ADDRESS_SOURCES)
    any_floor = records["floor"].notna()
    points = [
        (float(match[2]), float(match[1]))
        for value in records["geom_ewkt"].dropna()
        if (match := _POINT.search(str(value))) is not None
    ]

    cancelled_rows = seoul[seoul[STATUS].str.strip() == CANCELLED]
    by_closed = cancelled_rows[CLOSED_ON].map(parse_record_date).notna()
    by_cancel = ~by_closed & cancelled_rows[CANCELLED_ON].map(parse_record_date).notna()
    known_cancelled = CANCELLED in targets

    updated = [time for value in frame[SOURCE_UPDATED_AT] if (time := parse_source_time(value))]
    mgmt_counts = frame[MGMT_NO].value_counts()
    key_counts = frame.groupby([JURISDICTION, MGMT_NO]).size()

    return FileMeasure(
        file_name=path.name,
        size_bytes=path.stat().st_size,
        sha256=info.sha256,
        encoding=info.encoding,
        header=header,
        kind=kind,
        registered=registered,
        rows=len(frame),
        seoul_rows=stat.seoul_rows,
        non_seoul_prefixes=tuple(prefixes.most_common(_TOP)),
        statuses=_status_pairs(path, info.encoding),
        status_targets=targets,
        opened_range=(min(opened), max(opened)) if opened else (None, None),
        opened_unparsed=int(opened_raw.isna().sum()),
        placeholder_dates=tuple(placeholders),
        jibun_present=Share(int((frame[JIBUN_ADDR].str.strip() != "").sum()), len(frame)),
        road_present=Share(int((frame[ROAD_ADDR].str.strip() != "").sum()), len(frame)),
        jibun_parsed=Share(
            stat.seoul_rows - stat.pnu_failures.get("regex_mismatch", 0), stat.seoul_rows
        ),
        jibun_legacy=stat.jibun_legacy,
        jibun_sigungu_filled=stat.jibun_sigungu_filled,
        pnu=None if index is None else _pnu_breakdown(seoul, index),
        floor_address=Share(int(address_floor.sum()), len(records)),
        floor_address_2005=Share(int((address_floor & since_2005).sum()), int(since_2005.sum())),
        floor_any=Share(int(any_floor.sum()), len(records)),
        floor_any_2005=Share(int((any_floor & since_2005).sum()), int(since_2005.sum())),
        ho=Share(int(records["ho_list"].map(bool).sum()), len(records)),
        column_floor=None if kind.floor_columns is None else _column_floor(seoul),
        coords=Share(stat.with_coords, stat.seoul_rows),
        lat_range=_range(lat for lat, _ in points),
        lng_range=_range(lng for _, lng in points),
        coords_outside=Share(stat.coords_outside, stat.with_coords),
        source_updated_max=max(updated) if updated else None,
        area_column=plan[AREA],
        category_column=plan[CATEGORY],
        cancelled_column=plan[CANCELLED_ON],
        cancelled_filled=int((frame[CANCELLED_ON].str.strip() != "").sum()),
        cancelled_end=(
            (
                int(by_closed.sum()),
                int(by_cancel.sum()),
                int((~by_closed & ~by_cancel).sum()),
            )
            if known_cancelled
            else (0, 0, 0)
        ),
        duplicate_mgmt_rows=int(mgmt_counts[mgmt_counts > 1].sum()),
        duplicate_key_rows=int(key_counts[key_counts > 1].sum()),
        surge_cells=result.surge_cells,
        validation=validation,
        pnu_measured=index is not None,
    )


# ---- 식품 3종과 섞어 정규화 (T-131 수용 기준 "식품 3종 결과가 바뀌지 않는다") ----------


@dataclass(frozen=True)
class MixResult:
    """식품 3종만 정규화한 결과와, 다른 종류와 함께 정규화한 결과의 식품 3종 기록 비교."""

    food_records: int
    differing: Mapping[str, int]  # 기록 컬럼 → 값이 달라진 식품 3종 기록 수 (0인 컬럼은 뺀다)
    surge_cells_alone: int
    surge_cells_mixed: int
    bulk_alone: int  # 식품 3종 기록 중 `bulk_closure`
    bulk_mixed: int


def _text(value: object) -> str:
    """비교용 글자. 빈 값(`None`·NaN)은 한 가지로.

    `astype(str)`은 판다스 버전마다 빈 값을 다르게 둔다.
    """
    if value is None or (isinstance(value, float) and value != value):
        return "\x00"
    return repr(value)


def _comparable(records: pd.DataFrame) -> pd.DataFrame:
    keyed = records.sort_values([LICENSE_TYPE, "mgmt_no"], kind="stable").reset_index(drop=True)
    return keyed.map(_text)


def compare_mixing(
    food: pd.DataFrame,
    others: pd.DataFrame,
    index: LegalDongIndex,
    food_kinds: Sequence[str],
    statuses: Mapping[str, Mapping[str, str]] | None = None,
) -> MixResult:
    """`food`(식품 3종 정규화 입력)만 정규화한 기록과 `others`를 더해 정규화한 기록 중
    식품 3종을 비교한다.

    폐업 처리 급증일(docs/10 §5)은 셈 묶음(기준율 그룹, 그룹 없는 종류는 한 묶음)마다
    세므로(T-111) 기준율 그룹이 없는 종류를 섞어도 식품 3종은 같아야 한다 — 그 확인을
    `bulk_closure`·`surge_cells`로 보인다(`surge_cells_mixed`는 섞어 정규화한 결과의 식품 3종
    셈 묶음 값).
    """
    alone = normalize(food, index, statuses=statuses)
    mixed = normalize(pd.concat([food, others], ignore_index=True), index, statuses=statuses)
    mixed_food = mixed.records[mixed.records[LICENSE_TYPE].isin(food_kinds)]
    left = _comparable(alone.records)
    right = _comparable(mixed_food)
    if len(left) != len(right):
        raise ValueError("섞어 정규화한 식품 3종 기록 수가 다릅니다")
    differing = {
        column: int((left[column] != right[column]).sum())
        for column in RECORD_COLUMNS
        if (left[column] != right[column]).any()
    }
    return MixResult(
        food_records=len(left),
        differing=differing,
        surge_cells_alone=alone.surge_cells,
        # 섞어 정규화한 결과에서 식품 3종 셈 묶음의 (관할, 날짜) 수 (다른 셈 묶음은 세지 않는다)
        surge_cells_mixed=mixed.surge_count(food_kinds[0]).cells if food_kinds else 0,
        bulk_alone=int(alone.records["bulk_closure"].sum()),
        bulk_mixed=int(mixed_food["bulk_closure"].sum()),
    )


# ---- 리포트 ------------------------------------------------------------------------------------


def _dv_line(validation: Mapping[str, Any]) -> str:
    checks = validation["checks"]
    parts = []
    for name in sorted(checks, key=lambda key: int(key[2:])):
        result = checks[name]["result"]
        parts.append(f"{name} {'**실패**' if result == FAIL else result}")
    return ", ".join(parts)


def _date(value: date | None) -> str:
    return "—" if value is None else value.isoformat()


def _summary_row(measure: FileMeasure) -> str:
    code = f"`{measure.kind.code}`" if measure.registered else "(등록표에 없음)"
    failed = ", ".join(measure.validation["failed"]) or "없음"
    warned = ", ".join(measure.validation["warnings"]) or "없음"
    updated = "—" if measure.source_updated_max is None else measure.source_updated_max
    return (
        f"| {measure.kind.name} | {code} | {measure.rows:,} | {measure.seoul_rows:,} | "
        f"{len(measure.header)} | {measure.encoding} | {updated} | "
        f"{measure.floor_address_2005.percent()} | {measure.floor_any_2005.percent()} | "
        f"{measure.ho.percent()} | {measure.jibun_parsed.percent()} | "
        f"{'—' if measure.pnu is None else measure.pnu.failed.percent()} | {failed} | {warned} |"
    )


def _detail(measure: FileMeasure) -> list[str]:
    lines = [
        f"## {measure.kind.name} — `{measure.file_name}`",
        "",
        f"- 크기 {measure.size_bytes:,}바이트, SHA-256 `{measure.sha256}`",
        f"- 인코딩 {measure.encoding}, 컬럼 {len(measure.header)}개, 행 {measure.rows:,}",
        f"- 서울 행(지번·도로명 중 하나가 `서울특별시`로 시작, 또는 옛 표기 예외 — docs/10 §1.1) "
        f"{measure.seoul_rows:,}, 아닌 행 {measure.rows - measure.seoul_rows:,}",
    ]
    if measure.non_seoul_prefixes:
        prefixes = ", ".join(f"`{word}` {count:,}" for word, count in measure.non_seoul_prefixes)
        lines.append(f"  - 서울이 아닌 행의 지번주소 첫 낱말(상위 {_TOP}): {prefixes}")
    lines += [
        f"- 데이터 기준일(`데이터갱신시점` 최댓값): {measure.source_updated_max or '—'}",
        f"- 인허가일자 {_date(measure.opened_range[0])} ~ {_date(measure.opened_range[1])} "
        f"(자리표시 값 제외), 비었거나 형식이 다른 값 {measure.opened_unparsed:,}",
    ]
    if measure.placeholder_dates:
        hits = ", ".join(f"{column} {count:,}" for column, count in measure.placeholder_dates)
        dates = ", ".join(sorted(value.isoformat() for value in PLACEHOLDER_DATES))
        lines.append(f"  - 자리표시 날짜({dates}) → 모름(`None`): {hits}")
    lines += [
        f"- 면적 컬럼 {_column(measure.area_column)}, "
        f"업태 컬럼 {_column(measure.category_column)}, "
        f"인허가취소일자 {_column(measure.cancelled_column)}"
        + (f"(값 있는 행 {measure.cancelled_filled:,})" if measure.cancelled_column else ""),
        f"- 관리번호가 파일 안에서 두 번 이상 나오는 행 {measure.duplicate_mgmt_rows:,}, "
        f"(개방자치단체코드, 관리번호)로는 {measure.duplicate_key_rows:,}",
        f"- 지번주소 있음 {measure.jibun_present.text()}, 도로명주소 있음 "
        f"{measure.road_present.text()}",
        f"- 지번 정규식(docs/10 §2.1, 옛 표기 포함)으로 읽은 서울 행 {measure.jibun_parsed.text()}"
        f" — 그중 옛 표기 규칙 {measure.jibun_legacy:,}"
        f"(구를 관할 코드로 채움 {measure.jibun_sigungu_filled:,})",
    ]
    if measure.pnu is not None:
        pnu = measure.pnu
        reasons = ", ".join(f"`{reason}` {count:,}" for reason, count in pnu.reasons) or "없음"
        lines.append(f"- PNU 실패(DV6) {pnu.failed.text()}: {reasons}")
        lines += [f"  - `{reason}` — {form} {count:,}" for reason, form, count in pnu.forms]
        lines.append(
            f"  - 부번 없이 PNU를 만들었고 지번 꼬리가 `번지 N호`로 시작하는 행 {pnu.bunji_ho:,} "
            "(`N호`가 옛 표기의 부번일 수 있다 — docs/10 §2.1 남은 것)"
        )
    lines += [
        f"- 층(주소) 전체 {measure.floor_address.text()}, 2005년 이후 개업 "
        f"{measure.floor_address_2005.text()}",
    ]
    if measure.column_floor is not None:
        column = measure.column_floor
        lines += [
            f"- 층(주소 + 층 컬럼, docs/10 §3.1) 전체 {measure.floor_any.text()}, 2005년 이후 개업 "
            f"{measure.floor_any_2005.text()}",
            f"  - 층 컬럼으로 층이 나오는 서울 행 {column.from_columns.text()}. 주소와 둘 다 있는 "
            f"{column.both:,}행 중 같은 층 {column.agree.text()}, 주소에 층이 없어 채운 행 "
            f"{column.fills:,}",
        ]
    lines += [
        f"- 호 있음 {measure.ho.text()}",
        f"- 좌표 있음 {measure.coords.text()}, DV8 상자 밖 {measure.coords_outside.text()}",
    ]
    if measure.lat_range is not None and measure.lng_range is not None:
        lines.append(
            f"  - 변환 좌표 범위 위도 {measure.lat_range[0]:.4f}~{measure.lat_range[1]:.4f}, "
            f"경도 {measure.lng_range[0]:.4f}~{measure.lng_range[1]:.4f} (DV8 상자 위도 "
            f"{SEOUL_LAT[0]}~{SEOUL_LAT[1]}, 경도 {SEOUL_LNG[0]}~{SEOUL_LNG[1]})"
        )
    if measure.cancelled_column is not None and CANCELLED in measure.status_targets:
        by_closed, by_cancel, unknown = measure.cancelled_end
        lines.append(
            f"- 등록취소(`{CANCELLED}`) 서울 행의 끝 날짜: 폐업일자 {by_closed:,}, "
            f"인허가취소일자 {by_cancel:,}, 모름 {unknown:,}"
        )
    lines += [
        f"- 이 파일만으로 탐지한 폐업 처리 급증 (관할, 날짜) {measure.surge_cells:,}",
        f"- DV(이 파일만, 직전 값 없음): {_dv_line(measure.validation)}",
    ]
    if not measure.pnu_measured:
        lines.append(
            "  - DV6은 법정동 파일 없이 재서 `not_measured` — 지번 정규식 단계만 위에 적었다"
        )
    lines += ["", "| 영업상태명 | 상세영업상태명 | 행 | 내부 `status` |", "|---|---|---|---|"]
    for status, detail, count in measure.statuses:
        target = measure.status_targets.get(status)
        lines.append(
            f"| {status} | {detail or '(빈 값)'} | {count:,} | "
            f"{'**DV5 실패**' if target is None else target} |"
        )
    lines += ["", f"컬럼({len(measure.header)}): " + ", ".join(measure.header), ""]
    return lines


def _column(name: str | None) -> str:
    return "없음" if name is None else f"`{name}`"


def render_report(
    measures: Sequence[FileMeasure],
    *,
    source_dir: str,
    legal_dong: str | None,
    mix: MixResult | None = None,
    food_dir: str | None = None,
) -> str:
    lines = [
        f"# 인허가 원천 파일 실측 — `{source_dir}`",
        "",
        f"`python -m jobs.measure_license_files --dir {source_dir}"
        + (f" --legal-dong {legal_dong}" if legal_dong else "")
        + (f" --food-dir {food_dir}" if food_dir else "")
        + "`로 만든 파일이다(T-131, docs/03 D1.1). 같은 파일이면 같은 결과가 나온다. "
        f"정규화는 `parse_version` {PARSE_VERSION}의 `normalize()`를 파일마다 따로 돌렸다"
        "(DB를 쓰지 않는다 — 적재 전에 파일만 잰다). 업소 이름·주소는 적지 않는다.",
        "",
        "- 층 비율의 분모는 `license_record`에 들어갈 기록(서울 행 − DV4 격리)이고, 2005년 이후는 "
        "DV7과 같은 기준(인허가일자 2005-01-01 이후)이다",
        "- 서울 행은 docs/10 §1.1 정의(옛 표기 예외 포함, T-138)다. 지번 정규식 비율의 분모는 서울 "
        "행이다. 법정동 조회까지 한 PNU 실패율(DV6)은 "
        + ("법정동 파일로 쟀다" if legal_dong else "법정동 파일 없이 재서 빠졌다"),
        "",
        "| 종류 | 등록표 | 행 | 서울 행 | 컬럼 | 인코딩 | 데이터 기준일 | 층(주소, 2005~) | "
        "층(+층 컬럼, 2005~) | 호 | 지번 정규식 | PNU 실패(DV6) | DV 실패 | DV 경고 |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
        *(_summary_row(measure) for measure in measures),
        "",
    ]
    if mix is not None:
        changed = ", ".join(f"`{column}` {count:,}" for column, count in mix.differing.items())
        lines += [
            f"## 식품 3종과 섞어 정규화 (`{food_dir}`)",
            "",
            f"- 식품 3종 기록 {mix.food_records:,}건 중 값이 달라진 컬럼: {changed or '없음'}",
            f"- 폐업 처리 급증 (관할, 날짜): 식품 3종만 {mix.surge_cells_alone:,}, 섞으면 "
            f"{mix.surge_cells_mixed:,}. 식품 3종 기록의 `bulk_closure`: {mix.bulk_alone:,} → "
            f"{mix.bulk_mixed:,}",
            "",
        ]
    for measure in measures:
        lines += _detail(measure)
    return "\n".join(lines).rstrip() + "\n"
