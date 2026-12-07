"""업종(인허가 종류)의 응답 모양 (docs/30 §2 `license_kinds`, ADR-033, T-132).

화면은 업종 이름·그룹을 이 값으로만 그린다 — 웹에 업종 코드·이름 상수를 두지 않는다. 값은
API 프로세스가 읽은 저장소 등록표(`kinds.registry()`)에서 만든다. DB 사본 `license_kind`는
참조 무결성용이라 화면 이름(`label`)이 없다(docs/04 §2).

순수 계산만 한다.
"""

from collections.abc import Iterable

from pydantic import BaseModel, ConfigDict

from app.location.kinds import GroupShape, LicenseKind, Registry, base_rate_kinds, registry


class KindGroupOut(BaseModel):
    """업종 그룹 — 화면에서 업종을 묶어 보여 줄 단위 (docs/40 §13.3).

    `shape`: 화면이 그룹 이름 앞에 그리는 모양(`kinds.GROUP_SHAPES`, 그룹마다 다르다 — T-111).
    """

    model_config = ConfigDict(extra="forbid")

    code: str
    name: str
    shape: GroupShape


class LicenseKindOut(BaseModel):
    """업종 하나. `name` = 원천 개방서비스 이름, `label` = 화면 이름(없으면 `name`)."""

    model_config = ConfigDict(extra="forbid")

    code: str
    name: str
    label: str
    group: KindGroupOut


def kind_out(kind: LicenseKind, reg: Registry) -> LicenseKindOut:
    group = reg.group(kind.group)
    return LicenseKindOut(
        code=kind.code,
        name=kind.name,
        label=kind.label,
        group=KindGroupOut(code=group.code, name=group.name, shape=group.shape),
    )


def base_rate_kinds_out(reg: Registry | None = None) -> list[LicenseKindOut]:
    """기준율 그룹(`food3`)에 속한 종류, 등록표 순서 (층 응답 `base_rate_kinds`, docs/30 §2, T-111).

    화면이 기준율 카드를 숨길지(이 층에 이 종류의 기록이 없으면)와 카드의 기준 문구를 정한다
    (docs/40 §4.4-3). `/stats/model-card`의 `base_rate_kinds`와 같은 값이다(테스트로 검사).
    """
    current = reg if reg is not None else registry()
    return [kind_out(current.get(code), current) for code in base_rate_kinds(current)]


def registry_ordered(codes: Iterable[str], reg: Registry | None = None) -> list[str]:
    """종류 코드들 → 한 번씩, 등록표 순서. 등록표에 없는 코드는 그 뒤에 코드 문자열 순.

    필지 응답 층 목록의 `open_now_license_types`(docs/30 §2, T-133)가 쓴다. 등록표에 없는 코드도
    빼지 않는다 — 기록의 `license_type`처럼 코드는 그대로 나가고 이름만 `license_kinds`에 없다.
    """
    current = reg if reg is not None else registry()
    wanted = set(codes)
    known = [code for code in current.codes() if code in wanted]
    return known + sorted(wanted - set(known))


def license_kinds_out(
    codes: Iterable[str], reg: Registry | None = None
) -> tuple[list[LicenseKindOut], list[str]]:
    """기록의 종류 코드들 → (응답 `license_kinds`, 등록표에 없는 코드).

    응답 목록은 등록표 순서로 종류마다 한 번이다. 등록표에 없는 종류는 이름을 지어내지 않고
    목록에서 뺀다(ADR-003) — 빠진 코드는 정렬해 따로 돌려준다(경고 로그용). DB를 새 등록표로
    동기화했는데 API 프로세스는 아직 옛 등록표를 읽고 있는 배포 사이에 생길 수 있다.
    """
    current = reg if reg is not None else registry()
    wanted = set(codes)
    kinds = [kind_out(kind, current) for kind in current.kinds if kind.code in wanted]
    missing = sorted(wanted - {kind.code for kind in kinds})
    return kinds, missing
