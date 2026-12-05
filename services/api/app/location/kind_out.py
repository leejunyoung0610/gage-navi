"""업종(인허가 종류)의 응답 모양 (docs/30 §2 `license_kind`, ADR-033, T-132).

화면은 업종 이름·그룹을 이 값으로만 그린다 — 웹에 업종 코드·이름 상수를 두지 않는다. 값은
API 프로세스가 읽은 저장소 등록표(`kinds.registry()`)에서 만든다. DB 사본 `license_kind`는
참조 무결성용이라 화면 이름(`label`)이 없다(docs/04 §2).

순수 계산만 한다.
"""

from pydantic import BaseModel, ConfigDict

from app.location.kinds import LicenseKind, Registry, RegistryError, registry


class KindGroupOut(BaseModel):
    """업종 그룹 — 화면에서 업종을 묶어 보여 줄 단위 (docs/40 §13.3)."""

    model_config = ConfigDict(extra="forbid")

    code: str
    name: str


class LicenseKindOut(BaseModel):
    """기록의 업종. `name` = 원천 개방서비스 이름, `label` = 화면 이름(없으면 `name`)."""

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
        group=KindGroupOut(code=group.code, name=group.name),
    )


def license_kind_out(code: str, reg: Registry | None = None) -> LicenseKindOut | None:
    """종류 코드 → 응답 값. 등록표에 없는 종류면 None — 이름을 지어내지 않는다(ADR-003).

    DB를 새 등록표로 동기화했는데 API 프로세스는 아직 옛 등록표를 읽고 있는 배포 사이에
    생길 수 있다.
    """
    current = reg if reg is not None else registry()
    try:
        kind = current.get(code)
    except RegistryError:
        return None
    return kind_out(kind, current)
