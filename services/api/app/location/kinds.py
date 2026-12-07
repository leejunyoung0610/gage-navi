"""업종(인허가 종류) 등록표 읽기 (ADR-033, T-130, docs/03 D1).

다루는 인허가 종류의 정본은 같은 폴더의 `license_kinds.toml` 한 곳이다. 적재·정규화·통계·리포트는
종류 이름을 코드에 따로 적지 않고 이 모듈에서 읽는다. DB의 `license_kind`(docs/04 §2)는
`jobs.sync_license_kinds`가 옮긴 사본이고, 외래 키로 등록표에 없는 종류의 적재를 막는다.

순수 계산만 한다(파일 읽기 외 I/O 없음).
"""

import re
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, Literal, get_args

from app.location.source_columns import (
    FIXED_NAME_COLUMNS,
    MAY_BE_ABSENT,
    OPTIONAL_COLUMNS,
    REMAPPABLE,
    SOURCE_COLUMNS,
)

REGISTRY_PATH = Path(__file__).with_name("license_kinds.toml")

FOOD3 = "food3"
# 사전 등록을 마친 기준율 그룹 (docs/10 §7.2). 그룹을 더하려면 정의·판정 기준을 먼저 사전 등록하고
# `method_version`을 올린다(ADR-033). 등록표가 여기 없는 그룹을 쓰면 읽기에서 멈춘다
REGISTERED_BASE_RATE_GROUPS = (FOOD3,)
# 셈 묶음 (docs/10 §5·§6, T-111): 기준율 그룹이 없는 종류(표시 전용)를 모두 한데 묶은 이름.
# 폐업 처리 급증일과 신고 지연 의심은 셈 묶음 안에서만 센다(`Registry.count_group`)
DISPLAY_ONLY = "display_only"
assert DISPLAY_ONLY not in REGISTERED_BASE_RATE_GROUPS

_CODE = re.compile(r"[a-z][a-z0-9_]*")  # fullmatch로 쓴다 (`$`는 끝 줄바꿈을 받는다)
_DATASET = re.compile(r"[0-9]+")
_TOP_KEYS = frozenset({"group", "kind"})
_GROUP_KEYS = frozenset({"code", "name", "shape"})
# 업종 그룹의 화면 모양 (docs/40 §13.3, docs/03 D1.1 — T-111). 화면이 그룹 이름 앞에 그린다(색만으로
# 가르지 않는다). 웹 `GroupMark`가 같은 이름의 그림을 갖는다 — 모양을 더하면 둘 다 고친다.
# ▼는 폐업 처리 몰린 날 표시라 넣지 않는다
GroupShape = Literal["circle", "triangle", "square", "diamond", "star"]
GROUP_SHAPES: tuple[GroupShape, ...] = get_args(GroupShape)
_KIND_REQUIRED = frozenset({"code", "name", "dataset", "group", "active"})
_KIND_OPTIONAL = frozenset(
    {
        "label",
        "base_rate_group",
        "no_fixed_place_categories",
        # 원천 파일 형식 (T-131, docs/03 D1.1). 식품 3종 파일과 다를 때만 적는다
        "columns",
        "absent_columns",
        "floor_columns",
        # 관리번호가 관할마다 따로 매겨진 종류: 내부 키 = `{개방자치단체코드}-{관리번호}` (T-111)
        "mgmt_no_with_jurisdiction",
    }
)
_FLOOR_COLUMN_KEYS = frozenset({"ground", "basement"})


class RegistryError(ValueError):
    """등록표 파일이 규칙에 맞지 않거나, 등록표에 없는 종류를 찾았다."""


@dataclass(frozen=True)
class KindGroup:
    code: str
    name: str
    shape: GroupShape  # 화면 모양 (그룹마다 다르다 — T-111)


@dataclass(frozen=True)
class FloorColumns:
    """원천이 층을 따로 주는 컬럼 (docs/10 §3.1). 값은 이 종류 파일의 컬럼 이름."""

    ground: str  # 사용을 시작하는 지상층
    basement: str  # 사용을 시작하는 지하층


@dataclass(frozen=True)
class LicenseKind:
    code: str
    name: str  # 원천 개방서비스 이름
    label: str  # 화면 이름 (등록표 `label`, 없으면 `name`과 같다 — T-132)
    dataset: str | None  # 공공데이터포털 데이터셋 번호. 확인 전이면 None (`active = false`만)
    group: str
    base_rate_group: str | None
    no_fixed_place_categories: frozenset[str]
    active: bool
    # 원천 파일 형식 (T-131). 내부 컬럼(식품 3종 파일의 이름) → 이 종류 파일의 컬럼 이름.
    # 식품 3종과 다른 것만 둔다
    columns: tuple[tuple[str, str], ...] = ()
    absent_columns: frozenset[str] = frozenset()  # 이 종류의 파일에 없는 내부 컬럼
    floor_columns: FloorColumns | None = None
    # 내부 키 `mgmt_no` = `{개방자치단체코드}-{관리번호}` (docs/03 D1.1, 2026-12-06 사용자
    # 결정 — T-111). 관리번호가 관할마다 따로 매겨져 파일 안에서 겹치는 종류만
    mgmt_no_with_jurisdiction: bool = False

    def source_column(self, column: str) -> str | None:
        """내부 컬럼 → 이 종류 파일의 컬럼 이름. 파일에 없다고 적힌 컬럼이면 `None`."""
        if column in self.absent_columns:
            return None
        return dict(self.columns).get(column, column)

    def record_key(self, jurisdiction: str, mgmt_no: str) -> str:
        """원천 행 → 내부 키 `mgmt_no` (docs/03 D1.1, docs/04 `license_record`).

        `mgmt_no_with_jurisdiction`인 종류는 `{개방자치단체코드}-{관리번호}`(관할 코드는 정규화의
        `jurisdiction_code`처럼 앞뒤 공백을 뗀다), 아니면 원천 관리번호 그대로. 적재와 정규화가
        이 함수 하나로 만든다(T-111).
        """
        if self.mgmt_no_with_jurisdiction:
            return f"{jurisdiction.strip()}-{mgmt_no}"
        return mgmt_no


@dataclass(frozen=True)
class Registry:
    groups: tuple[KindGroup, ...]
    kinds: tuple[LicenseKind, ...]

    def codes(self) -> tuple[str, ...]:
        """등록표 순서 그대로의 모든 종류 코드."""
        return tuple(kind.code for kind in self.kinds)

    def active_codes(self) -> tuple[str, ...]:
        """적재할 수 있는 종류 코드 (`active = true`)."""
        return tuple(kind.code for kind in self.kinds if kind.active)

    def get(self, code: str) -> LicenseKind:
        for kind in self.kinds:
            if kind.code == code:
                return kind
        raise RegistryError(f"등록표에 없는 인허가 종류예요: {code}")

    def label(self, code: str) -> str:
        """화면에 쓰는 종류 이름 (등록표 `label`, 없으면 원천 이름 `name` — T-132).

        리포트처럼 원천 이름을 써야 하는 곳은 `get(code).name`을 쓴다.
        """
        return self.get(code).label

    def group(self, code: str) -> KindGroup:
        """업종 그룹 코드 → 그룹 (화면 묶음, docs/40 §13.3)."""
        for group in self.groups:
            if group.code == code:
                return group
        raise RegistryError(f"등록표에 없는 업종 그룹이에요: {code}")

    def members(self, base_rate_group: str) -> tuple[str, ...]:
        """기준율 그룹에 속한 종류 코드 (등록표 순서)."""
        return tuple(kind.code for kind in self.kinds if kind.base_rate_group == base_rate_group)

    def count_group(self, code: str) -> str:
        """종류의 셈 묶음 (docs/10 §5): 기준율 그룹, 없으면 `DISPLAY_ONLY`.

        등록표에 없는 종류(DB를 새 등록표로 동기화했는데 이 프로세스는 옛 등록표인 배포 사이)도
        기준율 그룹이 없는 것으로 본다 — 기준율 통계에 넣지 않는다(ADR-033 개정).
        """
        for kind in self.kinds:
            if kind.code == code:
                return kind.base_rate_group or DISPLAY_ONLY
        return DISPLAY_ONLY

    def count_groups(self, codes: Iterable[str]) -> dict[str, str]:
        """종류 코드 → 셈 묶음 (`count_group`)."""
        return {code: self.count_group(code) for code in codes}

    def display_only(self, codes: Iterable[str]) -> frozenset[str]:
        """`codes` 중 표시 전용 종류 — 셈 묶음이 `DISPLAY_ONLY`인 종류(기준율 그룹이 없거나 등록표에
        없는 종류, `count_group`과 같은 규칙).

        월 갱신 정규화에서 이 종류의 새 스냅샷은 검증에 실패해도 그 종류만 지난 반영 값으로 두고,
        이 종류만 새로 적재했으면 섞임 검사가 멈추지 않는다(docs/50 §2, T-140).
        """
        return frozenset(code for code in codes if self.count_group(code) == DISPLAY_ONLY)

    def no_fixed_place(self) -> dict[str, frozenset[str]]:
        """종류 코드 → 고정된 자리가 없는 업태 (docs/10 §1.1)."""
        return {kind.code: kind.no_fixed_place_categories for kind in self.kinds}


def _require_str(value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RegistryError(f"{where}: 비어 있지 않은 글자여야 해요")
    return value


def _check_keys(entry: Mapping[str, Any], allowed: frozenset[str], where: str) -> None:
    unknown = sorted(set(entry) - allowed)
    if unknown:
        raise RegistryError(f"{where}: 모르는 키 {', '.join(unknown)}")


def _parse_group(entry: object, index: int) -> KindGroup:
    where = f"group[{index}]"
    if not isinstance(entry, dict):
        raise RegistryError(f"{where}: 표여야 해요")
    _check_keys(entry, _GROUP_KEYS, where)
    missing = sorted(_GROUP_KEYS - set(entry))
    if missing:
        raise RegistryError(f"{where}: 빠진 키 {', '.join(missing)}")
    code = _require_str(entry["code"], f"{where}.code")
    if not _CODE.fullmatch(code):
        raise RegistryError(f"{where}.code: 영문 소문자·숫자·밑줄만 써요 ({code})")
    shape = _require_str(entry["shape"], f"{where}.shape")
    if shape not in GROUP_SHAPES:
        raise RegistryError(f"{where}.shape: {', '.join(GROUP_SHAPES)} 중 하나여야 해요 ({shape})")
    name = _require_str(entry["name"], f"{where}.name")
    return KindGroup(code=code, name=name, shape=shape)


def _parse_kind(entry: object, index: int, groups: frozenset[str]) -> LicenseKind:
    where = f"kind[{index}]"
    if not isinstance(entry, dict):
        raise RegistryError(f"{where}: 표여야 해요")
    _check_keys(entry, _KIND_REQUIRED | _KIND_OPTIONAL, where)
    missing = sorted(_KIND_REQUIRED - set(entry))
    if missing:
        raise RegistryError(f"{where}: 빠진 키 {', '.join(missing)}")

    code = _require_str(entry["code"], f"{where}.code")
    if not _CODE.fullmatch(code):
        raise RegistryError(f"{where}.code: 영문 소문자·숫자·밑줄만 써요 ({code})")
    group = _require_str(entry["group"], f"{where}.group")
    if group not in groups:
        raise RegistryError(f"{where}.group: [[group]]에 없는 그룹이에요 ({group})")
    active = entry["active"]
    if not isinstance(active, bool):
        raise RegistryError(f"{where}.active: true 또는 false여야 해요")
    dataset = _parse_dataset(entry["dataset"], active, where)

    base_rate_group: str | None = None
    if "base_rate_group" in entry:
        base_rate_group = _require_str(entry["base_rate_group"], f"{where}.base_rate_group")
        if base_rate_group not in REGISTERED_BASE_RATE_GROUPS:
            raise RegistryError(
                f"{where}.base_rate_group: 사전 등록하지 않은 기준율 그룹이에요 ({base_rate_group})"
            )

    categories = entry.get("no_fixed_place_categories", [])
    if not isinstance(categories, list) or not all(
        isinstance(item, str) and item.strip() for item in categories
    ):
        raise RegistryError(f"{where}.no_fixed_place_categories: 글자 목록이어야 해요")

    name = _require_str(entry["name"], f"{where}.name")
    # 화면 이름은 원천 이름과 다를 때만 적는다(지금은 제과점영업 → "제과점", T-132 전 화면 문구)
    label = _require_str(entry["label"], f"{where}.label") if "label" in entry else name

    columns, absent = _parse_columns(entry, where)
    floor_columns = _parse_floor_columns(entry.get("floor_columns"), where)
    _check_read_once(columns, absent, floor_columns, where)
    with_jurisdiction = entry.get("mgmt_no_with_jurisdiction", False)
    if not isinstance(with_jurisdiction, bool):
        raise RegistryError(f"{where}.mgmt_no_with_jurisdiction: true 또는 false여야 해요")
    return LicenseKind(
        code=code,
        name=name,
        label=label,
        dataset=dataset,
        group=group,
        base_rate_group=base_rate_group,
        no_fixed_place_categories=frozenset(categories),
        active=active,
        columns=columns,
        absent_columns=absent,
        floor_columns=floor_columns,
        mgmt_no_with_jurisdiction=with_jurisdiction,
    )


def _parse_dataset(value: object, active: bool, where: str) -> str | None:
    # 확인하지 않은 번호는 지어내지 않고 비워 둔다(AGENTS.md §2.3).
    # 적재할 수 있는 종류(active)는 번호가 있어야 한다
    if value == "" and not active:
        return None
    dataset = _require_str(value, f"{where}.dataset")
    if not _DATASET.fullmatch(dataset):
        raise RegistryError(f"{where}.dataset: 공공데이터포털 데이터셋 번호(숫자)여야 해요")
    return dataset


def _parse_columns(
    entry: Mapping[str, Any], where: str
) -> tuple[tuple[tuple[str, str], ...], frozenset[str]]:
    """`columns`(내부 컬럼 → 이 파일의 컬럼)와 `absent_columns`(이 파일에 없는 내부 컬럼)."""
    raw = entry.get("columns", {})
    if not isinstance(raw, dict):
        raise RegistryError(f"{where}.columns: 표여야 해요 (내부 컬럼 = 이 종류 파일의 컬럼)")
    columns: list[tuple[str, str]] = []
    for column, source in raw.items():
        if column in FIXED_NAME_COLUMNS:
            raise RegistryError(
                f"{where}.columns: 적재·실측이 원천 행을 이 이름 그대로 읽어 이름을 바꿀 수 없어요 "
                f"({column}) — docs/03 D1.1"
            )
        if column not in REMAPPABLE:
            raise RegistryError(f"{where}.columns: 이름을 바꿀 수 없는 컬럼이에요 ({column})")
        source = _require_str(source, f"{where}.columns.{column}")
        if source == column:
            raise RegistryError(f"{where}.columns.{column}: 이름이 같으면 적지 않아요")
        columns.append((column, source))

    absent = entry.get("absent_columns", [])
    if not isinstance(absent, list) or not all(isinstance(item, str) for item in absent):
        raise RegistryError(f"{where}.absent_columns: 글자 목록이어야 해요")
    for column in absent:
        if column not in MAY_BE_ABSENT:
            raise RegistryError(
                f"{where}.absent_columns: 빠지면 기록을 만들 수 없는 컬럼이에요 ({column})"
            )
    if len(set(absent)) != len(absent):
        raise RegistryError(f"{where}.absent_columns: 같은 컬럼이 두 번 나와요")
    both = sorted(set(absent) & set(raw))
    if both:
        raise RegistryError(f"{where}: columns와 absent_columns에 함께 있어요 ({', '.join(both)})")
    return tuple(columns), frozenset(absent)


def _parse_floor_columns(value: object, where: str) -> FloorColumns | None:
    if value is None:
        return None
    place = f"{where}.floor_columns"
    if not isinstance(value, dict):
        raise RegistryError(f"{place}: 표여야 해요 (ground, basement)")
    _check_keys(value, _FLOOR_COLUMN_KEYS, place)
    missing = sorted(_FLOOR_COLUMN_KEYS - set(value))
    if missing:
        raise RegistryError(f"{place}: 빠진 키 {', '.join(missing)}")
    ground = _require_str(value["ground"], f"{place}.ground")
    basement = _require_str(value["basement"], f"{place}.basement")
    if ground == basement:
        raise RegistryError(f"{place}: 지상층과 지하층이 같은 컬럼이에요")
    return FloorColumns(ground=ground, basement=basement)


def _check_read_once(
    columns: tuple[tuple[str, str], ...],
    absent: frozenset[str],
    floor: FloorColumns | None,
    where: str,
) -> None:
    """이 종류 파일에서 읽는 컬럼(이름을 바꾼 것·바꾸지 않은 것·선택 컬럼·층 컬럼)이 모두 다르다.

    `columns = { "소재지면적" = "사업장명" }`이면 사업장명을 면적으로도 읽게 된다 (T-139).
    파일에 없다고 적은 컬럼(`absent_columns`)은 읽지 않으므로 세지 않는다.
    """
    renamed = dict(columns)
    readers: dict[str, list[str]] = {}
    for column in (*SOURCE_COLUMNS, *OPTIONAL_COLUMNS):
        if column not in absent:
            readers.setdefault(renamed.get(column, column), []).append(column)
    if floor is not None:
        readers.setdefault(floor.ground, []).append("floor_columns.ground")
        readers.setdefault(floor.basement, []).append("floor_columns.basement")
    shared = [f"{source} ← {', '.join(used)}" for source, used in readers.items() if len(used) > 1]
    if shared:
        raise RegistryError(f"{where}: 파일 컬럼 하나를 두 번 읽을 수 없어요: {'; '.join(shared)}")


def _unique(codes: Iterable[str], what: str) -> None:
    seen: set[str] = set()
    for code in codes:
        if code in seen:
            raise RegistryError(f"{what} 코드가 두 번 나와요: {code}")
        seen.add(code)


def parse_registry(text: str) -> Registry:
    """등록표 TOML 글자 → `Registry`. 규칙에 맞지 않으면 `RegistryError`."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise RegistryError(f"TOML 형식 오류: {exc}") from exc
    _check_keys(data, _TOP_KEYS, "등록표")

    raw_groups = data.get("group", [])
    raw_kinds = data.get("kind", [])
    if not isinstance(raw_groups, list) or not raw_groups:
        raise RegistryError("등록표: [[group]]이 하나 이상 있어야 해요")
    if not isinstance(raw_kinds, list) or not raw_kinds:
        raise RegistryError("등록표: [[kind]]가 하나 이상 있어야 해요")

    groups = tuple(_parse_group(entry, index) for index, entry in enumerate(raw_groups))
    _unique((group.code for group in groups), "그룹")
    _unique((group.shape for group in groups), "그룹 모양")
    group_codes = frozenset(group.code for group in groups)
    kinds = tuple(_parse_kind(entry, index, group_codes) for index, entry in enumerate(raw_kinds))
    _unique((kind.code for kind in kinds), "종류")
    return Registry(groups=groups, kinds=kinds)


def load_registry(path: Path = REGISTRY_PATH) -> Registry:
    return parse_registry(path.read_text(encoding="utf-8"))


@cache
def registry() -> Registry:
    """저장소 등록표 (프로세스마다 한 번 읽는다)."""
    return load_registry()


def base_rate_kinds(reg: Registry | None = None) -> tuple[str, ...]:
    """기준율 통계에 쓰는 종류: 기준율 카드의 그룹(`food3`)에 속한 종류, 등록표 순서.

    통계 값(`record_prior`, 화면 층 규모·과거 폐업 횟수, `base_rate`, 모형 카드, 업종별 지표, 자료
    품질)은 이 종류의 기록만으로 계산한다. 종류 코드가 아니라 등록표 `base_rate_group`으로 고르므로
    기준율 그룹이 없는 종류(표시 전용)를 더해도 바뀌지 않는다(docs/10 §7.0, ADR-033 개정).
    """
    return (reg if reg is not None else registry()).members(FOOD3)
