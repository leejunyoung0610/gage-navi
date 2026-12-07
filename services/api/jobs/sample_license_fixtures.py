"""식품 3종 밖 인허가 파일에서 테스트 픽스처 행 고르기 (T-131 수용 기준).

    python -m jobs.sample_license_fixtures --dir data/raw/2026-12-06 [--out DIR]

등록표 종류의 원천 파일마다 아래 경우에 맞는 행을 파일 순서대로 몇 개씩 골라 같은 컬럼·같은
인코딩(CP949)의 작은 CSV로 쓴다. 전화번호는 지운다(AGENTS.md §2.7). 고른 이유는
`manifest.json`에 관리번호와 함께 적는다(업소 이름·주소는 적지 않는다). 무작위가 없어 같은
파일이면 같은 결과다.

경우: 층이 지번 꼬리에 / 도로명 상세에만 / 주소에 없음, 층 컬럼만(docs/10 §3.1) / 주소와 다름 /
범위 밖, 영업상태 값마다, 등록취소의 끝 날짜(폐업일자 / 인허가취소일자 / 모름), 폐업인데
폐업일자 없음, 자리표시 날짜, 서울 밖 주소(docs/10 §1.1), 지번 정규식 불일치, 파일 안에서
중복인 관리번호. T-138: 옛 지번 표기(시도·구 없음, 번지를 붙여 씀, 구가 적힌 옛 표기), 동 이름
뒤에 읽을 번지가 없음, 같은 이름의 법정동이 여러 구에 있는 동, 꼬리가 `번지 N호`인 지번.
"""

import argparse
import csv
import io
import json
import re
import sys
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from app.address.jurisdiction import jurisdiction_sigungu
from app.address.pnu import is_seoul_address, parse_jibun
from app.location.ingest.file_measure import kind_for_file
from app.location.ingest.kind_format import KindFormatError, column_plan, read_header
from app.location.ingest.license_file import has_seoul_address, inspect_file, iter_rows
from app.location.kinds import FOOD3, LicenseKind, registry
from app.location.normalize.floor_parser import floor_from_columns, parse_floor_text, road_detail
from app.location.normalize.records import CANCELLED, PLACEHOLDER_DATES, parse_date
from app.location.source_columns import (
    CANCELLED_ON,
    CLOSED_ON,
    FLOOR_COLUMN_BASEMENT,
    FLOOR_COLUMN_GROUND,
    JIBUN_ADDR,
    JURISDICTION,
    MGMT_NO,
    OPENED_ON,
    ROAD_ADDR,
    STATUS,
)

PHONE = "전화번호"
# 같은 이름의 법정동이 여러 구에 있는 동(`국토교통부_전국 법정동_20260630.csv`에서 서울 467개 중
# 이 둘뿐). 관악구 `신사동`은 법정동이 아니라 행정동이다 — docs/10 §2.1
SAME_NAME_DONGS = {"신사동": ("은평구", "관악구", "강남구"), "신정동": ("마포구", "양천구")}
_GLUED_NUMBER = re.compile(r"(?:산\s*)?\d")
_BUNJI_HO = re.compile(r"번지\s*\d+\s*호")
DEFAULT_OUT = Path(__file__).resolve().parents[1] / "tests" / "unit" / "data" / "license_files"
MANIFEST = "manifest.json"


@dataclass(frozen=True)
class Facts:
    """한 행에서 고르기 기준에 쓰는 값."""

    seoul: bool
    jibun_parsed: bool
    tail_floor: str | None
    road_floor: str | None
    column_floor: str | None
    column_raw: tuple[str, str]  # (지상, 지하) 원문
    status: str
    closed_on: date | None
    cancelled_on: date | None
    opened_placeholder: bool
    duplicate_mgmt_no: bool  # 파일 순서로 처음 중복되는 관리번호와 같다
    jibun_legacy: bool = False  # 옛 표기 규칙으로 읽음 (docs/10 §2.1)
    sigungu_filled: bool = False  # 구를 관할 코드로 채움
    glued_number: bool = False  # 동 이름에 번지를 붙여 씀
    no_number: bool = False  # 동 이름으로 시작하지만 뒤에 읽을 번지가 없음(번지 없음·5자리 등)
    dong: str | None = None  # (구, 동) — 읽었을 때
    sigungu: str | None = None
    bunji_ho: bool = False  # 부번 없이 읽었고 꼬리가 `번지 N호`로 시작


Rule = tuple[str, Callable[[Facts], bool], int]


def _out_of_range(raw: tuple[str, str]) -> bool:
    ground, basement = (value.strip() for value in raw)
    return (ground.isdigit() and int(ground) > 99) or (basement.isdigit() and int(basement) > 9)


def rules(kind: LicenseKind, statuses: list[str]) -> list[Rule]:
    """(이유, 맞는지, 몇 행) — 파일 순서대로 앞에서부터 채운다."""
    chosen: list[Rule] = [
        ("층: 지번 꼬리", lambda f: f.seoul and f.tail_floor is not None, 2),
        ("층: 도로명 상세에만", lambda f: f.seoul and not f.tail_floor and bool(f.road_floor), 2),
        (
            "층: 주소·층 컬럼 모두 없음",
            lambda f: f.seoul and _address_floor(f) is None and f.column_floor is None,
            1,
        ),
    ]
    if kind.floor_columns is not None:
        chosen += [
            (
                "층: 층 컬럼에만",
                lambda f: f.seoul and _address_floor(f) is None and f.column_floor is not None,
                2,
            ),
            (
                "층: 주소와 층 컬럼이 다름",
                lambda f: (
                    f.column_floor is not None and _address_floor(f) not in (None, f.column_floor)
                ),
                1,
            ),
            ("층 컬럼: 범위 밖 값", lambda f: _out_of_range(f.column_raw), 1),
        ]
    chosen += [(f"영업상태: {value}", _status_is(value), 2) for value in statuses]
    chosen += [
        ("등록취소: 끝 날짜 = 폐업일자", lambda f: f.status == CANCELLED and bool(f.closed_on), 1),
        (
            "등록취소: 끝 날짜 = 인허가취소일자",
            lambda f: f.status == CANCELLED and not f.closed_on and bool(f.cancelled_on),
            1,
        ),
        (
            "등록취소: 끝 날짜 모름",
            lambda f: f.status == CANCELLED and not f.closed_on and not f.cancelled_on,
            1,
        ),
        ("폐업인데 폐업일자 없음", lambda f: f.status == "폐업" and f.closed_on is None, 1),
        ("인허가일자 자리표시", lambda f: f.opened_placeholder, 1),
        ("주소: 서울 밖(docs/10 §1.1)", lambda f: not f.seoul, 2),
        ("주소: 지번 정규식 불일치(서울 행)", lambda f: f.seoul and not f.jibun_parsed, 2),
        ("관리번호: 파일 안에서 중복", lambda f: f.duplicate_mgmt_no, 2),
        # T-138 옛 지번 표기 (docs/10 §2.1)
        (
            "옛 표기: 시도·구 없음(구 = 관할 코드)",
            lambda f: f.seoul and f.sigungu_filled and not f.glued_number,
            2,
        ),
        (
            "옛 표기: 번지를 동 이름에 붙여 씀",
            lambda f: f.seoul and f.jibun_legacy and f.glued_number,
            2,
        ),
        ("옛 표기: 구가 적힘", lambda f: f.seoul and f.jibun_legacy and not f.sigungu_filled, 1),
        ("지번: 동 이름 뒤에 읽을 번지가 없음(서울 행)", lambda f: f.seoul and f.no_number, 1),
        ("지번: 부번 없음, 꼬리가 `번지 N호`", lambda f: f.seoul and f.bunji_ho, 1),
        (
            "지번: 같은 이름 동, 구가 적히지 않음(구 = 관할 코드)",
            lambda f: f.sigungu_filled and f.dong in SAME_NAME_DONGS,
            1,
        ),
    ]
    chosen += [
        (f"지번: 같은 이름 동 {dong}({sigungu})", _same_name(dong, sigungu), 1)
        for dong, sigungus in SAME_NAME_DONGS.items()
        for sigungu in sigungus
    ]
    return chosen


def _same_name(dong: str, sigungu: str) -> Callable[[Facts], bool]:
    return lambda f: f.seoul and (f.dong, f.sigungu) == (dong, sigungu)


def _glued(jibun: str, dong: str) -> bool:
    """동 이름 바로 뒤에 번지(또는 `산` + 번지)가 띄어쓰기 없이 붙어 있다."""
    at = jibun.find(dong)
    return at >= 0 and _GLUED_NUMBER.match(jibun, at + len(dong)) is not None


def _address_floor(facts: Facts) -> str | None:
    return facts.tail_floor or facts.road_floor


def _status_is(value: str) -> Callable[[Facts], bool]:
    return lambda facts: facts.status == value


def facts(row: dict[str, str], plan: Mapping[str, str | None], duplicated: bool) -> Facts:
    def value(column: str) -> str:
        source = plan.get(column)
        return "" if source is None else row[source]

    fallback = jurisdiction_sigungu(row[JURISDICTION])
    parts = parse_jibun(row[JIBUN_ADDR] or None, fallback)
    jibun = " ".join(row[JIBUN_ADDR].split())
    ground, basement = value(FLOOR_COLUMN_GROUND), value(FLOOR_COLUMN_BASEMENT)
    return Facts(
        seoul=has_seoul_address(row),
        jibun_parsed=parts is not None,
        tail_floor=None if parts is None else parse_floor_text(parts.tail),
        road_floor=parse_floor_text(road_detail(row[ROAD_ADDR] or None)),
        column_floor=floor_from_columns(ground, basement),
        column_raw=(ground, basement),
        status=row[STATUS].strip(),
        closed_on=parse_date(value(CLOSED_ON)),
        cancelled_on=parse_date(value(CANCELLED_ON)),
        opened_placeholder=parse_date(value(OPENED_ON)) in PLACEHOLDER_DATES,
        duplicate_mgmt_no=duplicated,
        jibun_legacy=parts is not None and parts.legacy,
        sigungu_filled=parts is not None and parts.sigungu_filled,
        glued_number=parts is not None and parts.legacy and _glued(jibun, parts.dong),
        no_number=parts is None and bool(jibun) and is_seoul_address(jibun, "", fallback),
        dong=None if parts is None else parts.dong,
        sigungu=None if parts is None else parts.sigungu,
        bunji_ho=parts is not None and parts.sub == 0 and _BUNJI_HO.match(parts.tail) is not None,
    )


def sample_file(
    path: Path, kind: LicenseKind
) -> tuple[list[str], list[dict[str, str]], dict[str, object]]:
    """(헤더, 고른 행(전화번호 지움), 매니페스트 항목)."""
    info = inspect_file(path)
    header = read_header(path, info.encoding)
    plan = column_plan(header, kind)
    counts = Counter(row[MGMT_NO] for row in iter_rows(path, info.encoding))
    # 중복 관리번호는 같은 번호를 쓰는 행 둘을 고른다(번호가 관할마다 따로 매겨지는지 보이려고)
    first_duplicate = next((number for number, count in counts.items() if count > 1), None)
    statuses = sorted(Counter(row[STATUS].strip() for row in iter_rows(path, info.encoding)))
    wanted = rules(kind, statuses)
    remaining = {reason: (match, limit) for reason, match, limit in wanted}
    chosen: list[dict[str, str]] = []
    reasons: list[dict[str, object]] = []
    source_rows = 0
    for row in iter_rows(path, info.encoding):
        source_rows += 1
        row_facts = facts(row, plan, row[MGMT_NO] == first_duplicate)
        hit = [
            reason for reason, (match, limit) in remaining.items() if limit > 0 and match(row_facts)
        ]
        if not hit:
            continue
        for reason in hit:
            match, limit = remaining[reason]
            remaining[reason] = (match, limit - 1)
        chosen.append({**row, PHONE: ""} if PHONE in row else dict(row))
        reasons.append({JURISDICTION: row[JURISDICTION], MGMT_NO: row[MGMT_NO], "reasons": hit})
    entry: dict[str, object] = {
        "file": path.name,
        "kind": kind.code,
        "source_sha256": info.sha256,
        "source_rows": source_rows,
        "rows": reasons,
        # 파일에 맞는 행이 하나도 없는 경우 (그 경우는 이 종류 픽스처로 시험하지 않는다)
        "not_found": [reason for reason, _, limit in wanted if remaining[reason][1] == limit],
    }
    return header, chosen, entry


def to_csv(header: list[str], rows: list[dict[str, str]]) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows([row[column] for column in header] for row in rows)
    return buffer.getvalue().encode("cp949")


def candidate_files(directory: Path) -> Iterator[tuple[Path, LicenseKind]]:
    """폴더에서 등록표 종류(식품 3종 밖)의 파일."""
    current = registry()
    food = set(current.members(FOOD3))
    for path in sorted(directory.glob("*.csv")):
        kind = kind_for_file(path, current)
        if kind is not None and kind.code not in food:
            yield path, kind


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="jobs.sample_license_fixtures", description="인허가 파일 픽스처 행 고르기 (T-131)"
    )
    parser.add_argument("--dir", type=Path, required=True, help="원천 파일 폴더")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="픽스처 폴더")
    args = parser.parse_args(argv)

    entries: list[dict[str, object]] = []
    written: dict[str, int] = {}
    try:
        for path, kind in candidate_files(args.dir):
            header, rows, entry = sample_file(path, kind)
            args.out.mkdir(parents=True, exist_ok=True)
            (args.out / path.name).write_bytes(to_csv(header, rows))
            entries.append(entry)
            written[path.name] = len(rows)
    except KindFormatError as exc:
        print(f"형식 확인 실패: {exc}", file=sys.stderr)
        return 1
    if not entries:
        print(f"{args.dir}에 등록표 종류(식품 3종 밖)의 파일이 없어요", file=sys.stderr)
        return 1
    manifest = {
        "source_dir": args.dir.name,
        "note": "T-131·T-138 픽스처. 원천 파일에서 아래 이유로 고른 행 그대로(전화번호만 지움). "
        "python -m jobs.sample_license_fixtures로 만든다",
        "files": entries,
    }
    (args.out / MANIFEST).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "job": "sample_license_fixtures",
                "files": written,
                "out": str(args.out),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
