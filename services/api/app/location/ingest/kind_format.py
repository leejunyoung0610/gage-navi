"""종류별 원천 파일 → 정규화 입력 (T-131, docs/03 D1.1).

인허가 종류마다 파일의 컬럼 구성이 다르다(서울 파일 24~51개, 식품 3종은 39개).
등록표(`license_kinds.toml`)의 `columns`·`absent_columns`·`floor_columns`로 이 종류 파일의
컬럼을 정규화가 쓰는 내부 컬럼(`app.location.source_columns`)에 맞춘다.

- 등록표가 있다고 한 컬럼이 파일에 없으면 멈춘다 — 파일 형식이 바뀐 것이므로 값을 지어내지 않는다
- 파일에 없다고 적힌 컬럼(`absent_columns`)과 없는 선택 컬럼(`인허가취소일자`)은 빈 값으로 둔다.
  정규화가 `None`으로 읽는다(ADR-003)
- 내부 컬럼 밖의 컬럼(전화번호 등)은 옮기지 않는다(AGENTS.md §2.7 — 전화번호는 `license_raw`에만)

DB를 쓰지 않는다. 파일 실측·시험은 파일을 이 모듈로 읽어 `normalize()`에 넣고, DB 정규화
(`normalize/job.py`)는 `license_raw.payload`(원문 컬럼명 그대로)를 같은 `column_plan`으로
읽는다(T-111). `관리번호`는 원문 그대로 둔다 — 내부 키는 `normalize()`가 등록표로 만든다
(`LicenseKind.record_key`).
"""

import csv
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

import pandas as pd

from app.location.ingest.license_file import LicenseFileError, inspect_file, iter_rows
from app.location.kinds import LicenseKind
from app.location.normalize.records import LICENSE_TYPE, SNAPSHOT_ID
from app.location.source_columns import (
    FLOOR_COLUMN_BASEMENT,
    FLOOR_COLUMN_GROUND,
    OPTIONAL_COLUMNS,
    SOURCE_COLUMNS,
)

# 정규화 입력의 컬럼 순서
FRAME_COLUMNS = (
    SNAPSHOT_ID,
    LICENSE_TYPE,
    *SOURCE_COLUMNS,
    *OPTIONAL_COLUMNS,
    FLOOR_COLUMN_GROUND,
    FLOOR_COLUMN_BASEMENT,
)


class KindFormatError(LicenseFileError):
    """파일 컬럼이 등록표에 적힌 이 종류의 형식과 다르다."""


def read_header(path: Path, encoding: str) -> list[str]:
    """파일의 첫 줄(컬럼 이름)."""
    with path.open(encoding=encoding, newline="") as handle:
        try:
            return next(csv.reader(handle))
        except StopIteration:
            raise LicenseFileError("빈 파일입니다") from None


def column_plan(header: Sequence[str], kind: LicenseKind) -> dict[str, str | None]:
    """내부 컬럼 → 이 파일에서 읽을 컬럼 이름(`None`이면 빈 값).

    등록표가 있다고 한 컬럼(이름을 바꾼 것 포함)이나 층 컬럼이 파일에 없으면 `KindFormatError`.
    """
    present = set(header)
    renamed = dict(kind.columns)
    plan: dict[str, str | None] = {}
    missing: list[str] = []
    for column in SOURCE_COLUMNS:
        source = kind.source_column(column)
        if source is not None and source not in present:
            missing.append(source)
        plan[column] = source
    for column in OPTIONAL_COLUMNS:
        source = kind.source_column(column)
        if source is not None and source not in present:
            # 등록표가 이름을 적어 둔 선택 컬럼이 없으면 형식이 바뀐 것이다. 적지 않았으면 빈 값
            if column in renamed:
                missing.append(source)
            source = None
        plan[column] = source
    floors = kind.floor_columns
    plan[FLOOR_COLUMN_GROUND] = None if floors is None else floors.ground
    plan[FLOOR_COLUMN_BASEMENT] = None if floors is None else floors.basement
    if floors is not None:
        missing += [name for name in (floors.ground, floors.basement) if name not in present]
    if missing:
        raise KindFormatError(
            f"{kind.name}({kind.code}) 파일에 등록표가 적은 컬럼이 없어요: {', '.join(missing)}. "
            "파일 형식이 바뀌었는지 확인하고 등록표(columns·absent_columns·floor_columns)를 고쳐요 "
            "(docs/03 D1.1)."
        )
    return plan


def to_frame(
    rows: Iterable[Mapping[str, str]],
    plan: Mapping[str, str | None],
    license_type: str,
    snapshot_id: int = 0,
) -> pd.DataFrame:
    """원천 행(`{원문 컬럼명: 값}`) → 정규화 입력(`FRAME_COLUMNS`, 값은 모두 원문 문자열).

    행을 한 번 훑으며 필요한 컬럼만 모은다(파일 전체 행을 사전으로 들고 있지 않는다).
    """
    pairs = [(column, source) for column in FRAME_COLUMNS[2:] if (source := plan.get(column))]
    values: dict[str, list[str]] = {column: [] for column, _ in pairs}
    count = 0
    for row in rows:
        count += 1
        for column, source in pairs:
            values[column].append(row[source])
    index = pd.RangeIndex(count)
    data: dict[str, pd.Series] = {
        SNAPSHOT_ID: pd.Series(snapshot_id, index=index, dtype=object),
        LICENSE_TYPE: pd.Series(license_type, index=index, dtype=object),
    }
    for column in FRAME_COLUMNS[2:]:
        collected = values.get(column)
        data[column] = pd.Series("" if collected is None else collected, index=index, dtype=object)
    return pd.DataFrame(data, columns=list(FRAME_COLUMNS))


def read_kind_file(path: Path, kind: LicenseKind, snapshot_id: int = 0) -> pd.DataFrame:
    """파일 하나를 이 종류의 형식으로 읽어 정규화 입력으로 만든다(인코딩은 `inspect_file`)."""
    encoding = inspect_file(path).encoding
    plan = column_plan(read_header(path, encoding), kind)
    return to_frame(iter_rows(path, encoding), plan, kind.code, snapshot_id)
