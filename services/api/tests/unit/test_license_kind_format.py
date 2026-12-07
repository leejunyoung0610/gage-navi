"""종류별 원천 파일 → 정규화 (T-131 수용 기준, docs/03 D1.1).

`tests/unit/data/license_files/`는 공공데이터포털 서울 파일(2026-12-06 내려받음)에서
`jobs.sample_license_fixtures`로 고른 **실제 행**이다(전화번호만 지움, 고른 이유는 `manifest.json`).
기대값은 원천 행의 값을 사람이 읽고 적었다(주석에 원문). 식품 3종 행과 `가상`이 붙은 값은
가상 예시다. 파일 읽기와 순수 함수로 시험한다(DB 적재·표시는 통합 시험 — T-111).
"""

import csv
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from app.address.pnu import LegalDongIndex
from app.address.pnu_report import is_seoul
from app.location.ingest.file_measure import (
    NOT_MEASURED,
    compare_mixing,
    kind_for_file,
    measure_file,
    render_report,
)
from app.location.ingest.kind_format import (
    FRAME_COLUMNS,
    KindFormatError,
    column_plan,
    read_kind_file,
    to_frame,
)
from app.location.ingest.license_file import has_seoul_address
from app.location.kinds import FOOD3, LicenseKind, registry
from app.location.normalize.records import LICENSE_TYPE, Normalized, normalize, seoul_mask
from app.location.source_columns import (
    AREA,
    CANCELLED_ON,
    CATEGORY,
    FLOOR_COLUMN_BASEMENT,
    FLOOR_COLUMN_GROUND,
    SOURCE_COLUMNS,
)
from jobs import measure_license_files, sample_license_fixtures
from tests.license_csv import write_csv

FIXTURES = Path(__file__).parent / "data" / "license_files"
MANIFEST = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
FILES = {entry["kind"]: FIXTURES / entry["file"] for entry in MANIFEST["files"]}
EMPTY_INDEX = LegalDongIndex({}, {})
PHONE = "전화번호"


def kind(code: str) -> LicenseKind:
    return registry().get(code)


def normalized(code: str) -> Normalized:
    return normalize(read_kind_file(FILES[code], kind(code)), EMPTY_INDEX)


def record(result: Normalized, mgmt_no: str, jurisdiction: str | None = None) -> dict[str, Any]:
    """원문 관리번호로 기록을 찾는다. 내부 키가 `{관할}-{관리번호}`인 종류(T-111)도 찾는다."""
    records = result.records
    keyed = records["jurisdiction_code"].astype(str) + "-" + mgmt_no
    matched = records[(records["mgmt_no"] == mgmt_no) | (records["mgmt_no"] == keyed)]
    if jurisdiction is not None:
        matched = matched[matched["jurisdiction_code"] == jurisdiction]
    assert len(matched) == 1, mgmt_no
    found: dict[str, Any] = matched.iloc[0].to_dict()
    return found


# ---- 픽스처 --------------------------------------------------------------------------------------


def test_fixtures_cover_every_candidate_kind_without_phone_numbers() -> None:
    """후보 6종의 실제 파일 일부, 종류마다 수십 행 이하, 전화번호는 비어 있다(AGENTS.md §2.7)."""
    current = registry()
    assert set(FILES) == set(current.codes()) - set(current.members(FOOD3))
    for code, path in FILES.items():
        assert kind_for_file(path, current) == kind(code)
        with path.open(encoding="cp949", newline="") as handle:
            rows = list(csv.DictReader(handle))
        assert 10 <= len(rows) <= 30
        assert all(row[PHONE] == "" for row in rows)


# ---- 어댑터: 파일 컬럼 → 정규화 입력 ----------------------------------------------------


@pytest.mark.parametrize(
    ("code", "area", "category", "cancelled", "floors"),
    [
        ("beauty", "소재지면적", "업태구분명", None, ("사용시작지상층", "사용시작지하층")),
        ("barber", "소재지면적", "업태구분명", None, ("사용시작지상층", "사용시작지하층")),
        ("pharmacy", "약국영업면적", None, "인허가취소일자", (None, None)),
        ("optician", "총면적", None, "인허가취소일자", (None, None)),
        ("karaoke", "시설면적", None, "인허가취소일자", (None, None)),
        ("pc_room", "시설면적", None, "인허가취소일자", (None, None)),
    ],
)
def test_column_plan_per_kind(
    code: str,
    area: str,
    category: str | None,
    cancelled: str | None,
    floors: tuple[str | None, str | None],
) -> None:
    """종류마다 다른 면적·업태 컬럼(docs/03 D1.1). 없는 컬럼은 지어내지 않고 빈 값(`None`)."""
    with FILES[code].open(encoding="cp949", newline="") as handle:
        header = next(csv.reader(handle))
    plan = column_plan(header, kind(code))
    assert (plan[AREA], plan[CATEGORY], plan[CANCELLED_ON]) == (area, category, cancelled)
    assert (plan[FLOOR_COLUMN_GROUND], plan[FLOOR_COLUMN_BASEMENT]) == floors
    # 나머지 내부 컬럼은 식품 3종 파일과 같은 이름
    same = [column for column in SOURCE_COLUMNS if column not in (AREA, CATEGORY)]
    assert all(plan[column] == column for column in same)


def test_frame_has_internal_columns_only() -> None:
    frame = read_kind_file(FILES["pharmacy"], kind("pharmacy"), snapshot_id=7)
    assert tuple(frame.columns) == FRAME_COLUMNS
    assert PHONE not in frame.columns and "약국영업면적" not in frame.columns
    assert set(frame[LICENSE_TYPE]) == {"pharmacy"} and set(frame["snapshot_id"]) == {7}
    assert set(frame[CATEGORY]) == {""} and set(frame[FLOOR_COLUMN_GROUND]) == {""}
    # 원천 `약국영업면적` → 내부 `소재지면적` (값은 원문 그대로)
    with FILES["pharmacy"].open(encoding="cp949", newline="") as handle:
        source = [row["약국영업면적"] for row in csv.DictReader(handle)]
    assert frame[AREA].tolist() == source


def test_missing_registered_column_stops(tmp_path: Path) -> None:
    """등록표가 있다고 한 컬럼이 파일에 없으면 형식이 바뀐 것 — 멈춘다(값을 지어내지 않는다)."""
    with FILES["beauty"].open(encoding="cp949", newline="") as handle:
        header = next(csv.reader(handle))
    for missing in ("사용시작지하층", "소재지면적", "관리번호"):
        with pytest.raises(KindFormatError, match=missing):
            column_plan([column for column in header if column != missing], kind("beauty"))
    with pytest.raises(KindFormatError, match="약국영업면적"):
        column_plan(["소재지면적" if c == "약국영업면적" else c for c in header], kind("pharmacy"))


def test_to_frame_streams_rows_and_fills_absent_columns() -> None:
    plan = column_plan([*SOURCE_COLUMNS, PHONE], kind("general_restaurant"))
    rows = [dict.fromkeys([*SOURCE_COLUMNS, PHONE], "가상") for _ in range(3)]
    frame = to_frame(iter(rows), plan, "general_restaurant")
    assert len(frame) == 3 and set(frame[CANCELLED_ON]) == {""}
    assert to_frame(iter([]), plan, "general_restaurant").columns.tolist() == list(FRAME_COLUMNS)


# ---- 정규화: 실제 행의 층·영업상태·날짜 ------------------------------------------------


def test_beauty_floor_columns() -> None:
    result = normalized("beauty")
    # 지번 "… 무악현대아파트 상가 205호", 도로명 "… 상가동 205호 (무악동)" — 주소에 층 없음,
    # 사용시작지상층 2
    assert (
        record(result, "3000000-212-2015-00016")["floor"],
        record(result, "3000000-212-2015-00016")["floor_source"],
    ) == ("2", "floor_columns")
    # 지번 꼬리 "2층", 사용시작지상층 3 → 주소가 먼저
    first = record(result, "3000000-211-2019-00004")
    assert (first["floor"], first["floor_source"]) == ("2", "jibun_tail")
    # 사용시작지하층 "11"(범위 밖), 주소 "을지로2구역지하쇼핑 을특15호" → 층 없음
    assert record(result, "3010000-215-2026-00004")["floor"] is None
    # 폐업인데 폐업일자 없음 → 모름, 지번 꼬리에 층 없음 → 사용시작지상층 1
    no_date = record(result, "3070000-213-1993-00004")
    assert (no_date["status"], no_date["closed_on"]) == ("closed", None)
    assert (no_date["floor"], no_date["floor_source"]) == ("1", "floor_columns")
    # 경기도 주소 → 서울 밖이라 기록에 없다
    assert (result.records["mgmt_no"] == "3090000-211-2012-00050").sum() == 0
    stat = result.stats["beauty"]
    assert stat.non_seoul_excluded == 2 and stat.floor_from_columns >= 3
    assert record(result, "3000000-212-2015-00016")["biz_category"] == "피부미용업"


def test_barber_placeholder_date_and_out_of_range_floor_column() -> None:
    result = normalized("barber")
    # 인허가일자 1900-01-01(자리표시) → 모름, 폐업일자 1980-12-06은 그대로
    placeholder = record(result, "3020000-203-1900-00021")
    assert (placeholder["opened_on"], placeholder["closed_on"]) == (None, date(1980, 12, 6))
    # 사용시작지상층 "118"은 호수(도로명 "… 1차 118호") — 층 없음
    assert record(result, "3170000-203-2022-00006")["floor"] is None
    # 지번 꼬리 "동양빌딩 102호", 도로명 "동양빌딩 1층 102호", 사용시작지상층 2
    # → 주소(도로명)가 먼저
    road = record(result, "3000000-203-2015-00006")
    assert (road["floor"], road["floor_source"]) == ("1", "road_detail")
    assert record(result, "3000000-203-2021-00001")["floor_source"] == "floor_columns"


def test_pharmacy_old_addresses_and_cancelled_status() -> None:
    result = normalized("pharmacy")
    # 직권폐업(취소/말소/만료/정지/중지) → other, 끝 날짜 = 폐업일자 2010-09-09
    cancelled = record(result, "PHMD120093000034084000002")
    assert (cancelled["status"], cancelled["status_raw"]) == ("other", "취소/말소/만료/정지/중지")
    assert cancelled["closed_on"] == date(2010, 9, 9)
    assert cancelled["area_m2"] == Decimal("30.00") and cancelled["biz_category"] is None
    # 지번 "… 교북동 82번지 2층" → 꼬리 "번지 2층"
    assert record(result, "PHMD119753000034084000004")["floor"] == "2"
    # 지번 없음, 도로명 "… 1층 (종로4가)" → 층은 도로명에서, PNU는 정규식 불일치
    no_jibun = record(result, "PHMD120163000034084000008")
    assert (no_jibun["floor"], no_jibun["pnu"]) == ("1", None)
    # 시도·구 없는 옛 지번은 T-138부터 서울 행이다(test_t138_* — docs/10 §1.1·§2.1).
    # 서울 밖으로 빠지는 것은 동 이름 뒤에 한글이 붙은 "중계본동택지개발지구3-15 …" 같은 두 행
    assert (result.records["mgmt_no"] == "PHMD119943100034084000032").sum() == 0
    # 자리표시 인허가일자, 지번 "… 여의도동 정우빌딩  13-25"는 정규식 불일치
    placeholder = record(result, "PHMD119003180034084000006")
    assert (placeholder["opened_on"], placeholder["pnu"]) == (None, None)
    stat = result.stats["pharmacy"]
    assert stat.unknown_status == {} and stat.non_seoul_excluded == 2
    # 법정동 조회 없이(빈 색인) 재서 읽은 행은 모두 dong_not_found — 정규식 불일치만 센다
    assert stat.pnu_failures["regex_mismatch"] == 4


def test_optician_transfer_and_duplicate_management_number() -> None:
    result = normalized("optician")
    # 전출(제외/삭제/전출) → other, 폐업일자 없음 → 끝 날짜 모름
    moved = record(result, "PHMB220163000034082200003")
    assert (moved["status"], moved["closed_on"], moved["area_m2"]) == (
        "other",
        None,
        Decimal("61.14"),
    )
    # 관리번호가 관할(중구·중랑구) 두 곳에 같은 값 — 파일 안에서 고유하지 않다. 내부 키에 관할
    # 코드를 붙여(등록표 `mgmt_no_with_jurisdiction`, T-111) DV2 겹침이 없다
    junggu = record(result, "PHMB220183010033082200001", "3010000")
    jungnang = record(result, "PHMB220183010033082200001", "3060000")
    assert (junggu["status"], jungnang["status"]) == ("open", "other")
    assert (junggu["mgmt_no"], jungnang["mgmt_no"]) == (
        "3010000-PHMB220183010033082200001",
        "3060000-PHMB220183010033082200001",
    )
    assert result.stats["optician"].duplicate_mgmt_no == 0
    # 지번 "서울특별시 종로구 종로1가 교보생명빌딩 10층" — 번지가 없어 정규식 불일치,
    # 꼬리를 못 얻어 층도 없음
    assert record(result, "PHMB220013000034082200001")["floor"] is None


def test_karaoke_cancelled_end_dates() -> None:
    """등록취소의 끝 날짜: 폐업일자 → 인허가취소일자 → 모름(2026-12-06 사용자 결정)."""
    result = normalized("karaoke")
    # 등록취소, 인허가취소일자 2026-08-18만 있음
    assert record(result, "CDFF3242051992000014")["closed_on"] == date(2026, 8, 18)
    # 직권말소, 폐업일자 2023-12-28
    assert record(result, "CDFF3242051996000014")["closed_on"] == date(2023, 12, 28)
    # 등록취소, 둘 다 없음 → 모름. 지번 꼬리 "지하1층"
    unknown = record(result, "CDFF3242052008000009")
    assert (unknown["status"], unknown["closed_on"], unknown["floor"]) == ("other", None, "B1")
    assert result.stats["karaoke"].unknown_status == {}


def test_pc_room_management_number_is_unique_only_with_jurisdiction() -> None:
    """노래연습장업·PC방의 관리번호는 관할마다 따로 매겨져 파일 안에서 겹친다.

    (개방자치단체코드, 관리번호)로는 겹치지 않는다 — 내부 키 `{관할}-{관리번호}`(2026-12-06
    사용자 결정, T-111 구현). DV2 겹침이 없다.
    """
    result = normalized("pc_room")
    jongno = record(result, "CDFF2241022008000059", "3000000")
    junggu = record(result, "CDFF2241022008000059", "3010000")
    assert (jongno["floor"], junggu["floor"]) == ("2", "B1")  # "(2층)", "지층"
    assert jongno["mgmt_no"] == "3000000-CDFF2241022008000059"
    assert result.stats["pc_room"].duplicate_mgmt_no == 0
    cancelled = record(result, "CDFF2241022008000048")  # 등록취소, 인허가취소일자 2009-07-15
    assert (cancelled["status"], cancelled["closed_on"]) == ("other", date(2009, 7, 15))
    moved = record(result, "CDFF2241022012000002")  # 전출, 폐업일자 2012-09-11은 그대로 둔다
    assert (moved["status"], moved["closed_on"], moved["floor"]) == (
        "other",
        date(2012, 9, 11),
        "1",
    )
    assert record(result, "CDFF2241021999000057")["closed_on"] is None  # 직권말소, 날짜 없음


# ---- 식품 3종 결과가 바뀌지 않는다 (수용 기준) -----------------------------------------

FOOD_INDEX = LegalDongIndex.from_rows([("1121510700", "서울특별시 광진구 화양동", False)])


def food_row(number: int, kind_code: str, **values: str) -> dict[str, object]:
    """식품 3종 가상 예시 행."""
    base: dict[str, object] = dict.fromkeys(FRAME_COLUMNS, "")
    base |= {
        "snapshot_id": 1,
        LICENSE_TYPE: kind_code,
        "개방자치단체코드": "3040000",
        "관리번호": f"3040000-101-2020-{number:05d}",
        "인허가일자": "2010-01-02",
        "영업상태명": "영업/정상",
        "소재지면적": "33.50",
        "사업장명": f"가상식당{number}",
        "업태구분명": "한식",
        "지번주소": f"서울특별시 광진구 화양동 {number}-1 가상상가 1층 101호",
        "도로명주소": "서울특별시 광진구 가상로 1, 1층 101호 (화양동)",
        "좌표정보(X)": "205000.0",
        "좌표정보(Y)": "450000.0",
        "데이터갱신시점": "2026-10-01 10:00:00",
    }
    return base | values


def food_frame() -> pd.DataFrame:
    """식품 3종 가상 예시 39행: 홀수 번호는 폐업(날짜가 흩어져 급증일이 없다), 짝수는 영업 중."""
    kinds = registry().members(FOOD3)
    rows = [
        food_row(n, kinds[n % 3], 영업상태명="폐업", 폐업일자=f"2020-0{1 + n % 9}-1{n % 9}")
        if n % 2
        else food_row(n, kinds[n % 3])
        for n in range(1, 40)
    ]
    return pd.DataFrame(rows, columns=list(FRAME_COLUMNS))


def all_candidate_frames() -> pd.DataFrame:
    return pd.concat(
        [read_kind_file(path, kind(code)) for code, path in FILES.items()], ignore_index=True
    )


def test_food3_records_do_not_change_when_new_kinds_are_normalized_together() -> None:
    """식품 3종만 정규화한 기록 = 후보 6종 실제 행과 함께 정규화한 기록의 식품 3종 (모든 컬럼)."""
    food = food_frame()
    mix = compare_mixing(food, all_candidate_frames(), FOOD_INDEX, registry().members(FOOD3))
    assert mix.food_records == len(food)
    assert mix.differing == {}
    assert (mix.bulk_alone, mix.bulk_mixed) == (0, 0)
    alone = normalize(food, FOOD_INDEX)
    mixed = normalize(pd.concat([food, all_candidate_frames()], ignore_index=True), FOOD_INDEX)
    for code in registry().members(FOOD3):
        assert mixed.stats[code] == alone.stats[code]


def test_count_groups_keep_food3_surge_flags() -> None:
    """폐업 처리 급증일은 셈 묶음마다 센다(docs/10 §5, 2026-12-07 사용자 결정 — T-111).

    새 종류(표시 전용)의 폐업이 같은 관할·날짜에 있어도 식품 3종 기록의 `bulk_closure`는 그대로다.
    T-131 발견(정규화 입력 전체로 세면 바뀐다)은 셈 묶음을 하나로 줄였을 때의 결과로 남긴다.
    """
    food_kind = registry().members(FOOD3)[0]
    rows = []
    for day in range(1, 5):  # 평소: 하루 2건
        for _ in range(2):
            rows.append(
                food_row(len(rows) + 1, food_kind, 영업상태명="폐업", 폐업일자=f"2020-03-0{day}")
            )
    for _ in range(25):  # 그날 식품 25건 — 30건 미만이라 혼자서는 급증일이 아니다
        rows.append(food_row(len(rows) + 1, food_kind, 영업상태명="폐업", 폐업일자="2020-03-09"))
    food = pd.DataFrame(rows, columns=list(FRAME_COLUMNS))
    others = pd.DataFrame(
        [
            food_row(100 + n, "beauty", 영업상태명="폐업", 폐업일자="2020-03-09")
            | {"관리번호": f"3040000-211-2020-{n:05d}"}
            for n in range(5)
        ],
        columns=list(FRAME_COLUMNS),
    )
    mix = compare_mixing(food, others, FOOD_INDEX, [food_kind])
    assert (mix.surge_cells_alone, mix.surge_cells_mixed) == (0, 0)
    assert (mix.bulk_alone, mix.bulk_mixed) == (0, 0)
    assert mix.differing == {}
    # 셈 묶음을 하나로 줄이면(T-131 때의 정의) 그날 식품 25 + 미용 5 = 30건이 급증일이 된다
    mixed = pd.concat([food, others], ignore_index=True)
    together = normalize(
        mixed, FOOD_INDEX, count_groups={code: "all" for code in mixed[LICENSE_TYPE].unique()}
    )
    flagged = together.records[together.records[LICENSE_TYPE] == food_kind]["bulk_closure"]
    assert (together.surge_cells, int(flagged.sum())) == (1, 25)
    # 셈 묶음마다: 미용업 5건은 그 묶음에서도 급증일이 아니다
    apart = normalize(mixed, FOOD_INDEX)
    assert (apart.surge_cells, sorted(apart.surge_by_group)) == (0, ["display_only", "food3"])


# ---- T-138 옛 지번 표기: 실제 행 (docs/10 §1.1·§2.1) -----------------------------------------
# 법정동코드는 가상 예시(99로 시작)다. 이름은 실제 법정동 이름 — 신사동은 강남구·은평구 둘 다 있다.

LEGACY_CODES = {
    "서울특별시 종로구 효제동": "9911016700",
    "서울특별시 종로구 인의동": "9911016800",
    "서울특별시 종로구 창신동": "9911017400",
    "서울특별시 종로구 종로5가": "9911016500",
    "서울특별시 종로구 명륜4가": "9911015900",
    "서울특별시 종로구 관수동": "9911015300",
    "서울특별시 중구 오장동": "9914014700",
    "서울특별시 용산구 이촌동": "9917012900",
    "서울특별시 강남구 신사동": "9968010700",
    "서울특별시 은평구 신사동": "9938011400",
}
LEGACY_INDEX = LegalDongIndex.from_rows((code, name, False) for name, code in LEGACY_CODES.items())


def legacy_normalized(code: str) -> Normalized:
    return normalize(read_kind_file(FILES[code], kind(code)), LEGACY_INDEX)


def pnu_for(name: str, main: int, sub: int = 0) -> str:
    return f"{LEGACY_CODES[name]}1{main:04d}{sub:04d}"


def test_t138_no_sido_no_sigungu_takes_sigungu_from_jurisdiction() -> None:
    """시도·구 없는 옛 표기(도로명 없음) → 서울 행, 구는 관할 코드(3000000 = 종로구)의 구."""
    result = legacy_normalized("optician")
    # 지번 "효제동298-1"(번지도 붙여 씀), 도로명 없음
    assert record(result, "PHMB219903000034082200001")["pnu"] == pnu_for(
        "서울특별시 종로구 효제동", 298, 1
    )
    # 지번 "창신동 23-76 브라운스톤 106호" → 꼬리에서 호
    changsin = record(result, "PHMB220073000034082200004")
    assert changsin["pnu"] == pnu_for("서울특별시 종로구 창신동", 23, 76)
    assert changsin["ho_list"] == ["106"]
    # 지번 "인의동 48-2 효성주얼리시티 제이지 1038~1042호"
    assert record(result, "PHMB220063000034082200008")["pnu"] == pnu_for(
        "서울특별시 종로구 인의동", 48, 2
    )
    stat = result.stats["optician"]
    assert stat.jibun_legacy == 7 and stat.jibun_sigungu_filled == 6


def test_t138_number_glued_to_dong_name() -> None:
    result = legacy_normalized("pharmacy")
    # 지번 "서울특별시 종로구 종로5가182-4"
    assert record(result, "PHMD120063000034084000010")["pnu"] == pnu_for(
        "서울특별시 종로구 종로5가", 182, 4
    )
    # 지번 "서울특별시 종로구명륜4가 94-2" — 구와 동 사이 띄어쓰기도 없다
    assert record(result, "PHMD120063000034084000008")["pnu"] == pnu_for(
        "서울특별시 종로구 명륜4가", 94, 2
    )
    # 지번 "서울특별시 중구오장동 139-16"(안경업, 중구 관할)
    optician = legacy_normalized("optician")
    assert record(optician, "PHMB219913010033082200059", "3010000")["pnu"] == pnu_for(
        "서울특별시 중구 오장동", 139, 16
    )


def test_t138_no_lot_number_stays_unknown() -> None:
    """번지가 없으면 PNU를 지어 채우지 않는다(ADR-003)."""
    pharmacy = legacy_normalized("pharmacy")
    # 지번 "서울특별시 중구 만리동1가", 도로명 없음 → 서울 행, PNU·층 없음
    no_number = record(pharmacy, "PHMD119763010033084000085")
    assert (no_number["pnu"], no_number["floor"]) == (None, None)
    optician = legacy_normalized("optician")
    # 지번 "서울특별시 종로구 종로1가 교보생명빌딩 10층" → 꼬리를 얻지 못해 층도 없다
    kyobo = record(optician, "PHMB220013000034082200001")
    assert (kyobo["pnu"], kyobo["floor"]) == (None, None)


def test_t138_admin_dong_names_are_not_mapped() -> None:
    """행정동 이름은 법정동으로 바꾸지 않는다 — 서울 행으로 넣고 PNU는 없다."""
    pharmacy = legacy_normalized("pharmacy")
    # 지번 "서울특별시 중구 신당5동140-10"
    assert record(pharmacy, "PHMD120073010033084000008")["pnu"] is None
    optician = legacy_normalized("optician")
    # 지번 "숭인2동759"(종로구 관할, 도로명 없음)
    assert record(optician, "PHMB219913000034082200006")["pnu"] is None


def test_t138_same_dong_name_in_several_sigungu() -> None:
    """신사동은 강남구·은평구 둘 다 법정동이고 관악구에는 행정동으로 있다. 동 이름만으로 구를 고르지
    않는다 — 적힌 구, 없으면 관할 구."""
    pharmacy = legacy_normalized("pharmacy")
    gangnam = "서울특별시 강남구 신사동"
    # 지번 "신사동 638-2호,3호 반도빌딩 1층 101호"(강남구 관할, 구가 적히지 않음) → 맨 앞 필지
    assert record(pharmacy, "PHMD120033220033084000022")["pnu"] == pnu_for(gangnam, 638, 2)
    # 지번 "서울특별시 강남구 신사동 514-18" / "서울특별시 은평구 신사동 22-37"
    assert record(pharmacy, "PHMD120263220033084000012")["pnu"] == pnu_for(gangnam, 514, 18)
    assert record(pharmacy, "PHMD120253110032084000010")["pnu"] == pnu_for(
        "서울특별시 은평구 신사동", 22, 37
    )
    # 지번 "서울특별시 관악구 신사동 527-9" — 관악구 신사동은 법정동이 아니다. 다른 구의 신사동을
    # 고르지 않는다
    assert record(pharmacy, "PHMD120033200033084000012")["pnu"] is None
    optician = legacy_normalized("optician")
    # 지번 "신사동 615 현대상가2층"(강남구 관할) → 꼬리 "현대상가2층"에서 층
    shinsa = record(optician, "PHMB219923220033082200001")
    assert (shinsa["pnu"], shinsa["floor"], shinsa["floor_source"]) == (
        pnu_for(gangnam, 615),
        "2",
        "jibun_tail",
    )


def test_t138_known_limit_bunji_ho_keeps_sub_zero() -> None:
    """알려진 한계(docs/10 §2.1 남은 것): `N번지 M호`의 M은 옛 표기의 부번일 수 있으나 지금은
    읽지 않는다 — 식품 3종에도 이 꼴이 있어 T-138에서는 바꾸지 않았다(제안 티켓)."""
    pharmacy = legacy_normalized("pharmacy")
    # 지번 "서울특별시 종로구 관수동 17번지 1호" → 17-0 (17-1일 수 있다)
    assert record(pharmacy, "PHMD119753000034084000002")["pnu"] == pnu_for(
        "서울특별시 종로구 관수동", 17
    )
    # 지번 "이촌동 300번지 15호"(용산구 관할, 시도·구 없음) → 300-0 (300-15일 수 있다)
    assert record(pharmacy, "PHMD120123020033084000011")["pnu"] == pnu_for(
        "서울특별시 용산구 이촌동", 300
    )


def test_t138_seoul_filter_is_one_definition() -> None:
    """적재 수(`has_seoul_address`)·정규화(`seoul_mask`)·PNU 실패율 잡(`pnu_report.is_seoul`)이
    실제 행마다 같은 답을 낸다(docs/10 §1.1)."""
    for path in FILES.values():
        with path.open(encoding="cp949", newline="") as handle:
            rows = list(csv.DictReader(handle))
        frame = pd.DataFrame(rows).fillna("")
        mask = seoul_mask(frame).tolist()
        assert mask == [has_seoul_address(row) for row in rows]
        assert mask == [
            is_seoul(row["지번주소"], row["도로명주소"], row["개방자치단체코드"]) for row in rows
        ]


def test_t138_measure_file_breaks_down_pnu_failures() -> None:
    measure = measure_file(FILES["pharmacy"], kind("pharmacy"), registered=True, index=LEGACY_INDEX)
    assert measure.pnu is not None
    assert measure.pnu.failed.whole == measure.seoul_rows == 27
    # 관수동 17번지 1호, 이촌동 300번지 15호·27호
    assert measure.pnu.bunji_ho == 3
    forms = {(reason, form) for reason, form, _ in measure.pnu.forms}
    assert ("regex_mismatch", "지번주소 빈 값") in forms
    assert ("dong_not_found", "이름이 `…N동`·`…본동`(행정동 모양)") in forms
    report = render_report([measure], source_dir="가상", legal_dong="가상")
    assert f"- PNU 실패(DV6) {measure.pnu.failed.text()}" in report
    assert "부번 없이 PNU를 만들었고 지번 꼬리가 `번지 N호`로 시작하는 행 3" in report


# ---- 실측 잡·픽스처 잡 ---------------------------------------------------------------------------


def test_measure_file_on_fixture() -> None:
    measure = measure_file(FILES["karaoke"], kind("karaoke"), registered=True)
    assert (measure.rows, measure.encoding, len(measure.header)) == (23, "cp949", 50)
    assert measure.area_column == "시설면적" and measure.category_column is None
    assert measure.cancelled_end == (2, 2, 1)  # 폐업일자 / 인허가취소일자 / 모름 (서울 행)
    # 관리번호는 관할마다 따로 매겨 같은 번호가 나온다(T-138 픽스처의 신사동·신정동 행 포함)
    assert measure.duplicate_mgmt_rows == 4 and measure.duplicate_key_rows == 0
    assert measure.pnu is None  # 법정동 파일 없이 쟀다
    assert measure.validation["checks"]["DV6"]["result"] == NOT_MEASURED
    # 내부 키 `{관할}-{관리번호}`(등록표 `mgmt_no_with_jurisdiction`, T-111)라 DV2를 통과한다
    assert measure.validation["checks"]["DV2"] == {"result": "pass", "duplicates": 0}
    assert measure.validation["failed"] == []
    beauty = measure_file(FILES["beauty"], kind("beauty"), registered=True)
    assert beauty.column_floor is not None and beauty.column_floor.fills >= 3
    report = render_report([measure, beauty], source_dir="가상", legal_dong=None)
    assert "| 노래연습장업 | `karaoke` | 23 |" in report
    assert (
        "등록취소(`취소/말소/만료/정지/중지`) 서울 행의 끝 날짜: "
        "폐업일자 2, 인허가취소일자 2, 모름 1" in report
    )
    assert "층 컬럼으로 층이 나오는 서울 행" in report
    # 업소 이름·주소·전화번호는 리포트에 없다
    with FILES["karaoke"].open(encoding="cp949", newline="") as handle:
        names = [row["사업장명"] for row in csv.DictReader(handle)]
    assert not any(name in report for name in names if len(name) >= 4)


def test_measure_job_writes_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "report.md"
    assert measure_license_files.main(["--dir", str(FIXTURES), "--out", str(out)]) == 0
    line = json.loads(capsys.readouterr().out)
    assert {item["kind"] for item in line["files"]} == set(FILES)
    first = out.read_text(encoding="utf-8")
    # 같은 파일이면 같은 결과 (멱등)
    assert measure_license_files.main(["--dir", str(FIXTURES), "--out", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == first


def test_measure_job_compares_with_food_files(tmp_path: Path) -> None:
    food_dir = tmp_path / "food"
    food_dir.mkdir()
    food = food_frame()
    rows = food[food[LICENSE_TYPE] == "general_restaurant"][list(SOURCE_COLUMNS)].astype(str)
    write_csv(
        food_dir / "식품_일반음식점_서울특별시.csv",
        rows=rows.to_numpy().tolist(),
        columns=list(SOURCE_COLUMNS),
    )
    out = tmp_path / "report.md"
    args = ["--dir", str(FIXTURES), "--out", str(out), "--food-dir", str(food_dir)]
    assert measure_license_files.main(args) == 0
    report = out.read_text(encoding="utf-8")
    assert "## 식품 3종과 섞어 정규화" in report
    assert "값이 달라진 컬럼: 없음" in report


def test_measure_job_stops_on_changed_format(tmp_path: Path) -> None:
    source = tmp_path / "raw"
    source.mkdir()
    with FILES["pharmacy"].open(encoding="cp949", newline="") as handle:
        rows = list(csv.reader(handle))
    rows[0] = ["면적" if column == "약국영업면적" else column for column in rows[0]]
    write_csv(source / "건강_약국_서울특별시.csv", rows=rows[1:], columns=rows[0])
    out = tmp_path / "report.md"
    assert measure_license_files.main(["--dir", str(source), "--out", str(out)]) == 1
    assert not out.exists()


def test_sample_job_blanks_phone_numbers(tmp_path: Path) -> None:
    """픽스처 잡은 고른 행의 전화번호를 지우고 고른 이유를 관리번호와 함께 적는다."""
    source = tmp_path / "raw"
    source.mkdir()
    with FILES["barber"].open(encoding="cp949", newline="") as handle:
        rows = list(csv.reader(handle))
    phone = rows[0].index(PHONE)
    for row in rows[1:]:
        row[phone] = "02-0000-0000"  # 가상 예시
    write_csv(source / FILES["barber"].name, rows=rows[1:], columns=rows[0])
    out = tmp_path / "fixtures"
    assert sample_license_fixtures.main(["--dir", str(source), "--out", str(out)]) == 0
    with (out / FILES["barber"].name).open(encoding="cp949", newline="") as handle:
        sampled = list(csv.DictReader(handle))
    assert sampled and all(row[PHONE] == "" for row in sampled)
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    entry = manifest["files"][0]
    assert entry["kind"] == "barber" and len(entry["rows"]) == len(sampled)
    assert "02-0000-0000" not in (out / "manifest.json").read_text(encoding="utf-8")
    assert any("층: 층 컬럼에만" in row["reasons"] for row in entry["rows"])
