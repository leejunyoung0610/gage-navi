"""모형 카드: 설정별 계산, 결론 유지 판정, `model_card.payload` 구조 (docs/10 §7.3).

순수 계산만 한다.
"""

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from app.location.history.build import METHOD_VERSION, SCALES, SINCE
from app.location.kinds import FOOD3, registry
from app.location.stats import w0
from app.location.stats.base_rate import (
    BucketRate,
    Setting,
    bucket_rates,
    build_cohort,
    censored_rates,
    cohort_to,
    separated,
    wilson_ci,
)
from app.location.stats.biz_category import (
    BizCategoriesOut,
    biz_category_stats,
    excluded_scales,
    rate_cohort,
    survival_cohort,
)
from app.location.stats.floor_scale import (
    RECORD_COUNT_RANGES,
    floor_record_count,
    has_open_neighbor,
    record_count_range,
    scale_at_open,
    scale_full_history,
)
from app.location.stats.model import (
    SE,
    SPEC,
    TEST_FROM,
    TEST_UNTIL,
    TRAIN_UNTIL,
    LogitFit,
    fit_by_sigungu,
    fit_logit,
    model_frame,
    out_of_time,
)
from app.location.stats.region import RegionRatesOut, region_rates

SEOUL = "11"
ALL_SCALES = "all"  # base_rate.floor_scale: 규모로 나누지 않은 값
# 기준율 그룹 food3의 종류 (등록표 순서). `LicenseTypeOut`의 필드와 같아야 한다 — 사전 등록한
# 민감도 분해라서 필드를 등록표에서 만들지 않고 고정해 두고, 테스트가 둘이 같은지 본다(T-130)
LICENSE_TYPES = registry().members(FOOD3)
_RATE = Decimal("0.0001")  # base_rate.rate와 같은 자릿수 (docs/04)

Bucket = Literal["0", "1", "2", "3", "4+"]

# 속성별 3년 내 폐업률 (docs/10 §7.3 `by_attribute`, T-109). 경계는 계산 전에 정했다
FLOOR_POSITIONS = ("basement", "ground", "upper", "other")
PYEONG_M2 = Fraction(400, 121)  # 1평
AREA_BANDS = ("unknown", "lt10", "10-20", "20-30", "30-50", "50+")
_AREA_EDGES_PYEONG = (10, 20, 30, 50)  # lt10 | 10-20 | 20-30 | 30-50 | 50+
SHORT_DAYS = 30  # 면적 미상 설명용. 결과를 본 뒤 고른 값 — 판정·정의에 쓰지 않는다


def quantize(value: Decimal) -> Decimal:
    return value.quantize(_RATE, rounding=ROUND_HALF_UP)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class BucketOut(_Model):
    bucket: Bucket
    n: int
    events: int
    rate: Decimal
    ci: tuple[Decimal, Decimal]


class LogitOut(_Model):
    n: int
    or_per_prior: float
    ci: tuple[float, float]
    p: float


class OtherFloorOut(_Model):
    or_per_prior: float
    ci: tuple[float, float]
    or_other_floor: float


class MainLogitOut(LogitOut):
    spec: str
    se: str
    with_other_floor_control: OtherFloorOut | None


class SigunguOut(_Model):
    sigungu: str
    n: int
    # 적합하지 못한 시군구는 값이 없다
    or_: float | None = Field(alias="or")
    ci: tuple[float, float] | None


class OutOfTimeOut(_Model):
    train: str
    test: str
    auc_base: float
    auc_with_prior: float


class DataOut(_Model):
    snapshot_label: str
    license_group: str
    as_of: date
    cohort_from: date
    cohort_to: date
    n: int
    event_rate: Decimal
    # 계산 바탕 스냅샷 id (T-114 — 같은 라벨·버전에 다른 바탕이면 덮어쓰지 않는다)
    snapshot_ids: list[int] | None = None
    # 덮어쓴 카드의 바탕(되돌린 스냅샷이 섞여 무효였던 카드, T-127). 덮어쓰지 않았으면 없다
    replaced_snapshot_ids: list[int] | None = None


class SettingOut(_Model):
    bulk_exclusion: Literal["none", "surge_rule", "w0_citywide_100"]
    convenience_store: Literal["excluded", "included"]
    exclude_stale: Literal["none", "same_ho", "same_ho_or_area"]
    floor_unknown: Literal["all", "exclude_parcels_with_floorless_closure"]


class SettingResult(_Model):
    """설정 하나의 결과와 판정 (a)(b)."""

    is_default: bool
    n: int
    event_rate: Decimal
    buckets: list[BucketOut]
    logit: LogitOut | None  # 적합하지 못했으면 없다 → (b)는 거짓
    criterion_a: bool
    criterion_b: bool


class BulkExclusionOut(_Model):
    none: SettingResult
    surge_rule: SettingResult
    w0_citywide_100: SettingResult


class ConvenienceStoreOut(_Model):
    excluded: SettingResult
    included: SettingResult


class ExcludeStaleOut(_Model):
    none: SettingResult
    same_ho: SettingResult
    same_ho_or_area: SettingResult


class FloorUnknownOut(_Model):
    all: SettingResult
    exclude_parcels_with_floorless_closure: SettingResult


class CensoredBucketOut(_Model):
    bucket: Bucket
    n: int
    censored: int
    rate: float
    ci: tuple[float, float]


class CensoredOut(_Model):
    n: int
    buckets: list[CensoredBucketOut]


class LicenseTypeOut(_Model):
    """인허가 종류별 결과. 판정에 넣지 않는다 (docs/10 §7.3)."""

    general_restaurant: SettingResult
    rest_restaurant: SettingResult
    bakery: SettingResult


class SensitivityOut(_Model):
    bulk_exclusion: BulkExclusionOut
    convenience_store: ConvenienceStoreOut
    exclude_stale: ExcludeStaleOut
    floor_unknown: FloorUnknownOut
    bulk_as_censored: CensoredOut
    license_type: LicenseTypeOut


class ScaleResult(_Model):
    """층 규모 하나의 결과와 판정. `holds`가 거짓이면 그 규모의 기준율을 화면에 쓰지 않는다."""

    n: int
    event_rate: Decimal
    buckets: list[BucketOut]
    logit: LogitOut | None
    criterion_a: bool
    criterion_b: bool
    holds: bool


class FloorScaleOut(_Model):
    single: ScaleResult
    small: ScaleResult
    large: ScaleResult


class RecordCountOut(_Model):
    range: str
    n: int
    events: int
    rate: Decimal


class FloorRecordCountOut(_Model):
    """기본 설정 `4+` 버킷을 층의 기록 수로 나눈 값 (기록이 많은 층의 비중)."""

    four_plus: list[RecordCountOut]


class FailureOut(_Model):
    axis: str
    value: str
    criterion: Literal["a", "b"]
    detail: str


class RobustnessOut(_Model):
    holds: bool
    failures: list[FailureOut]


class OpenNeighborOut(_Model):
    """단독으로 분류됐지만 개업일에 다른 점포가 영업 중이던 기록. 사후 참고 — 판정은 그대로다."""

    single_n: int
    with_open_neighbor_n: int
    share: Decimal
    without_open_neighbor: SettingResult  # 그 기록을 뺀 단독


class GroupRateOut(_Model):
    group: str
    n: int
    events: int
    rate: Decimal
    ci: tuple[Decimal, Decimal]


class AreaUnknownOut(_Model):
    """면적 미상 그룹 설명용 (docs/10 §7.3, 결과를 본 뒤 더함). 판정·정의에 쓰지 않는다."""

    n: int
    area_null: int
    area_zero_or_less: int
    closed_within_30_days: int
    closed_within_30_days_share: Decimal


class AttributeOut(_Model):
    """속성별 3년 내 폐업률. 판정 밖 참고 — 방법론 페이지만 쓴다 (docs/10 §7.3)."""

    floor_position: list[GroupRateOut]
    area_band: list[GroupRateOut]
    open_year: list[GroupRateOut]
    area_unknown: AreaUnknownOut | None = None  # 면적 미상 기록이 없으면 null


class ModelCardPayload(_Model):
    """`model_card.payload`. W0 재현 모드에는 설정·민감도·판정이 없다."""

    data: DataOut
    default_setting: SettingOut | None
    base_rates: list[BucketOut]
    logit: MainLogitOut | None
    by_sigungu: list[SigunguOut]
    out_of_time: OutOfTimeOut | None
    sensitivity: SensitivityOut | None
    robustness: RobustnessOut | None
    by_floor_scale: FloorScaleOut | None
    by_floor_scale_full_history: FloorScaleOut | None  # 비교용. 판정·화면에 쓰지 않는다
    floor_record_count: FloorRecordCountOut | None
    single_with_open_neighbor: OpenNeighborOut | None  # 사후 참고
    by_attribute: AttributeOut | None = None  # T-109 전 카드에는 없다
    by_region: RegionRatesOut | None = None  # 구별 3년 내 폐업률 (T-124 전 카드에는 없다)
    # 업종별 3년 내 폐업률·절반이 닫기까지 기간 (T-119 전 카드에는 없다, docs/10 §7.6)
    by_biz_category: BizCategoriesOut | None = None


@dataclass(frozen=True)
class ScopeRate:
    """`base_rate` 한 행 (범위 × 층 규모 × 버킷)."""

    scope_code: str
    rate: BucketRate
    floor_scale: str = ALL_SCALES


@dataclass(frozen=True)
class Computation:
    method_version: str
    license_group: str
    cohort_from: date
    cohort_to: date
    card: ModelCardPayload
    rates: list[ScopeRate]


# 기본 설정에서 한 번에 한 항목만 바꾼다 (docs/10 §7.3)
VARIANTS: list[tuple[str, str, Setting]] = [
    ("bulk_exclusion", "none", Setting(bulk_exclusion="none")),
    ("bulk_exclusion", "surge_rule", Setting()),
    ("bulk_exclusion", "w0_citywide_100", Setting(bulk_exclusion="w0_citywide_100")),
    ("convenience_store", "excluded", Setting()),
    ("convenience_store", "included", Setting(convenience_store="included")),
    ("exclude_stale", "none", Setting()),
    ("exclude_stale", "same_ho", Setting(exclude_stale="same_ho")),
    ("exclude_stale", "same_ho_or_area", Setting(exclude_stale="same_ho_or_area")),
    ("floor_unknown", "all", Setting()),
    (
        "floor_unknown",
        "exclude_parcels_with_floorless_closure",
        Setting(floor_unknown="exclude_parcels_with_floorless_closure"),
    ),
]


def bucket_out(rate: BucketRate) -> BucketOut:
    return BucketOut(
        bucket=rate.bucket,
        n=rate.n,
        events=rate.events,
        rate=quantize(rate.rate),
        ci=(quantize(rate.ci_low), quantize(rate.ci_high)),
    )


def _event_rate(cohort: pd.DataFrame) -> Decimal:
    if cohort.empty:
        return Decimal(0)
    return quantize(Decimal(int(cohort["event"].sum())) / Decimal(len(cohort)))


def _logit_out(fit: LogitFit) -> LogitOut:
    return LogitOut(n=fit.n, or_per_prior=fit.or_per_prior, ci=(fit.ci_low, fit.ci_high), p=fit.p)


def setting_result(
    cohort: pd.DataFrame, fit: LogitFit | None, *, is_default: bool
) -> SettingResult:
    """판정 (a): 4+와 0의 Wilson 구간이 겹치지 않음. (b): OR 95% 구간 하한 > 1."""
    rates = bucket_rates(cohort)
    return SettingResult(
        is_default=is_default,
        n=len(cohort),
        event_rate=_event_rate(cohort),
        buckets=[bucket_out(rate) for rate in rates],
        logit=None if fit is None else _logit_out(fit),
        criterion_a=separated(rates),
        criterion_b=fit is not None and fit.ci_low > 1,
    )


def failure_detail(result: SettingResult | ScaleResult, criterion: str) -> str:
    if criterion == "a":
        by_bucket = {bucket.bucket: bucket for bucket in result.buckets}
        parts = [
            f"{name}: {b.rate} ({b.ci[0]}~{b.ci[1]}, n={b.n})" if b else f"{name}: 기록 없음"
            for name, b in (("0", by_bucket.get("0")), ("4+", by_bucket.get("4+")))
        ]
        return ", ".join(parts)
    if result.logit is None:
        return "로지스틱 적합 실패(수렴하지 않음 또는 적합 불가)"
    low, high = result.logit.ci
    return f"OR {result.logit.or_per_prior:.4f} ({low:.4f}~{high:.4f}), n={result.logit.n}"


def judge(results: dict[tuple[str, str], SettingResult]) -> RobustnessOut:
    """모든 설정에서 (a)(b)가 참이어야 결론이 유지된다."""
    failures: list[FailureOut] = []
    default_seen = False
    for (axis, value), result in results.items():
        # 기본 설정은 축마다 한 번씩 들어 있다 — 실패는 한 번만 적는다
        if result.is_default and default_seen:
            continue
        default_seen = default_seen or result.is_default
        for name, passed in (("a", result.criterion_a), ("b", result.criterion_b)):
            if not passed:
                failures.append(
                    FailureOut(
                        axis="default" if result.is_default else axis,
                        value="default" if result.is_default else value,
                        criterion=name,
                        detail=failure_detail(result, name),
                    )
                )
    return RobustnessOut(holds=not failures, failures=failures)


def _main_logit(frame: pd.DataFrame, fit: LogitFit | None) -> MainLogitOut | None:
    if fit is None:
        return None
    other = fit_logit(frame, other_floor=True)
    return MainLogitOut(
        **_logit_out(fit).model_dump(),
        spec=SPEC,
        se=SE,
        with_other_floor_control=None
        if other is None or other.or_other_floor is None
        else OtherFloorOut(
            or_per_prior=other.or_per_prior,
            ci=(other.ci_low, other.ci_high),
            or_other_floor=other.or_other_floor,
        ),
    )


def _by_sigungu(frame: pd.DataFrame, labels: dict[str, str], *, cluster: bool) -> list[SigunguOut]:
    return [
        SigunguOut(
            sigungu=labels.get(item.sigungu, item.sigungu),
            n=item.n,
            or_=None if item.fit is None else item.fit.or_per_prior,
            ci=None if item.fit is None else (item.fit.ci_low, item.fit.ci_high),
        )
        for item in fit_by_sigungu(frame, cluster=cluster)
    ]


def _out_of_time(frame: pd.DataFrame) -> OutOfTimeOut | None:
    result = out_of_time(frame)
    if result is None:
        return None
    return OutOfTimeOut(
        train=f"{SINCE.year}-{TRAIN_UNTIL}",
        test=f"{TEST_FROM}-{TEST_UNTIL}",
        auc_base=result.auc_base,
        auc_with_prior=result.auc_with_prior,
    )


def _scope_rates(
    cohort: pd.DataFrame, *, by_sigungu: bool, floor_scale: str = ALL_SCALES
) -> list[ScopeRate]:
    rates = [ScopeRate(SEOUL, rate, floor_scale) for rate in bucket_rates(cohort)]
    if by_sigungu:
        for code, rows in cohort[cohort["sigungu_code"].notna()].groupby("sigungu_code", sort=True):
            rates += [ScopeRate(str(code), rate, floor_scale) for rate in bucket_rates(rows)]
    return rates


def _subset_result(cohort: pd.DataFrame) -> SettingResult:
    """기본 설정 코호트의 한 부분(층 규모·인허가 종류)에 판정 (a)(b)를 다시 적용한다."""
    return setting_result(cohort, fit_logit(model_frame(cohort)), is_default=False)


def by_floor_scale(cohort: pd.DataFrame, scale: "pd.Series[str]") -> FloorScaleOut:
    """층 규모별 결과. `scale`은 코호트 기록의 층 규모."""
    results = {}
    for name in SCALES:
        result = _subset_result(cohort[scale[cohort.index] == name])
        results[name] = ScaleResult(
            **result.model_dump(exclude={"is_default"}),
            holds=result.criterion_a and result.criterion_b,
        )
    return FloorScaleOut(**results)


def _single_with_open_neighbor(
    cohort: pd.DataFrame, scale: "pd.Series[str]", neighbor: "pd.Series[bool]"
) -> OpenNeighborOut:
    single = cohort[scale[cohort.index] == "single"]
    crowded = neighbor[single.index]
    return OpenNeighborOut(
        single_n=len(single),
        with_open_neighbor_n=int(crowded.sum()),
        share=quantize(Decimal(int(crowded.sum())) / Decimal(len(single)))
        if len(single)
        else Decimal(0),
        without_open_neighbor=_subset_result(single[~crowded]),
    )


def _floor_record_count(cohort: pd.DataFrame, count: "pd.Series[int]") -> FloorRecordCountOut:
    four_plus = cohort[cohort["prior"] >= 4]
    ranges = record_count_range(count[four_plus.index])
    rows = []
    for label, _ in RECORD_COUNT_RANGES:
        events = four_plus.loc[ranges == label, "event"]
        if len(events):
            n, closed = len(events), int(events.sum())
            rows.append(
                RecordCountOut(
                    range=label, n=n, events=closed, rate=quantize(Decimal(closed) / Decimal(n))
                )
            )
    return FloorRecordCountOut(four_plus=rows)


def floor_position(floor: "pd.Series[str]") -> "pd.Series[str]":
    """층키 → 지하(`B{n}`)·1층·2층 이상(숫자 2 이상)·그 밖(`RF` 등)."""
    text_floor = floor.astype(str)
    number = pd.to_numeric(text_floor.where(text_floor.str.fullmatch(r"\d+")), errors="coerce")
    result = pd.Series("other", index=floor.index, dtype="object")
    result[text_floor.str.fullmatch(r"B\d+")] = "basement"
    result[number == 1] = "ground"
    result[number >= 2] = "upper"  # noqa: PLR2004 — 정의의 "2층 이상"
    return result


def area_band(area_m2: "pd.Series[float]") -> "pd.Series[str]":
    """면적(㎡) → 면적대. 평 = ㎡ × 121/400, 경계는 위 구간(이상)에 넣는다. 없음·0 이하는 미상."""
    edges = [float(PYEONG_M2 * edge) for edge in _AREA_EDGES_PYEONG]
    positive = area_m2.notna() & (area_m2 > 0)
    index = np.searchsorted(edges, area_m2[positive].to_numpy(dtype="float64"), side="right")
    result = pd.Series("unknown", index=area_m2.index, dtype="object")
    result[positive] = np.array(AREA_BANDS[1:], dtype="object")[index]
    return result


def _group_rates(
    cohort: pd.DataFrame, groups: "pd.Series[str]", order: list[str]
) -> list[GroupRateOut]:
    grouped = cohort["event"].astype(int).groupby(groups)
    sizes, sums = grouped.size(), grouped.sum()
    rows = []
    for name in order:
        if name not in sizes.index:
            continue
        n, events = int(sizes[name]), int(sums[name])
        low, high = wilson_ci(events, n)
        rows.append(
            GroupRateOut(
                group=name,
                n=n,
                events=events,
                rate=quantize(Decimal(events) / Decimal(n)),
                ci=(quantize(low), quantize(high)),
            )
        )
    return rows


def _area_unknown(cohort: pd.DataFrame, bands: "pd.Series[str]") -> AreaUnknownOut | None:
    unknown = cohort[bands == "unknown"]
    if unknown.empty:
        return None
    short = int((unknown["event"] & (unknown["tenure_days"] <= SHORT_DAYS)).sum())
    nulls = int(unknown["area_m2"].isna().sum())
    return AreaUnknownOut(
        n=len(unknown),
        area_null=nulls,
        area_zero_or_less=len(unknown) - nulls,
        closed_within_30_days=short,
        closed_within_30_days_share=quantize(Decimal(short) / Decimal(len(unknown))),
    )


def by_attribute(cohort: pd.DataFrame) -> AttributeOut:
    """기본 설정 코호트를 속성 하나씩으로 나눈 3년 내 폐업률 (서울 전체, 다른 속성 통제 없음)."""
    years = cohort["opened_on"].dt.year.astype(int).astype(str)
    bands = area_band(cohort["area_m2"])
    return AttributeOut(
        floor_position=_group_rates(cohort, floor_position(cohort["floor"]), list(FLOOR_POSITIONS)),
        area_band=_group_rates(cohort, bands, list(AREA_BANDS)),
        open_year=_group_rates(cohort, years, sorted(years.unique())),
        area_unknown=_area_unknown(cohort, bands),
    )


def compute(
    records: pd.DataFrame,
    as_of: date,
    sigungu_labels: dict[str, str],
    region_codes: list[str] | None = None,
) -> Computation:
    """method_version `2026.10.1`: 기본 설정의 기준율·모형과 민감도 설정들, 판정.

    `region_codes`(구 목록)를 주면 구별 3년 내 폐업률(`by_region`, docs/10 §7.5)과 업종별 지표
    (`by_biz_category`, docs/10 §7.6)도 계산한다.
    """
    last_opened = cohort_to(as_of)
    default = Setting()
    cohorts: dict[Setting, pd.DataFrame] = {}
    frames: dict[Setting, pd.DataFrame] = {}
    fits: dict[Setting, LogitFit | None] = {}
    results: dict[tuple[str, str], SettingResult] = {}
    for axis, value, setting in VARIANTS:
        if setting not in cohorts:
            cohorts[setting] = build_cohort(records, setting, last_opened)
            frames[setting] = model_frame(cohorts[setting])
            fits[setting] = fit_logit(frames[setting])
        results[(axis, value)] = setting_result(
            cohorts[setting], fits[setting], is_default=setting == default
        )

    cohort, frame = cohorts[default], frames[default]
    censored_cohort = build_cohort(records, default, last_opened, keep_surge=True)
    by_axis: dict[str, dict[str, SettingResult]] = {}
    for (axis, value), result in results.items():
        by_axis.setdefault(axis, {})[value] = result
    # 판정 밖: 인허가 종류별 (docs/10 §7.3)
    by_axis["license_type"] = {
        kind: _subset_result(cohort[cohort["license_type"] == kind]) for kind in LICENSE_TYPES
    }
    scale = scale_at_open(records, as_of)
    scales = by_floor_scale(cohort, scale)
    holds = {name: getattr(scales, name).holds for name in SCALES}
    rates = _scope_rates(cohort, by_sigungu=True)
    for name in SCALES:
        # 판정이 깨진 규모의 기준율은 저장하지 않는다 (docs/10 §7.3)
        if getattr(scales, name).holds:
            rates += _scope_rates(
                cohort[scale[cohort.index] == name], by_sigungu=True, floor_scale=name
            )
    sensitivity = SensitivityOut.model_validate(
        {
            **by_axis,
            "bulk_as_censored": {
                "n": len(censored_cohort),
                "buckets": [
                    {
                        "bucket": rate.bucket,
                        "n": rate.n,
                        "censored": rate.censored,
                        "rate": rate.rate,
                        "ci": (rate.ci_low, rate.ci_high),
                    }
                    for rate in censored_rates(censored_cohort)
                ],
            },
        }
    )
    card = ModelCardPayload(
        data=DataOut(
            snapshot_label=as_of.strftime("%Y-%m"),
            license_group=FOOD3,
            as_of=as_of,
            cohort_from=SINCE,
            cohort_to=last_opened,
            n=len(cohort),
            event_rate=_event_rate(cohort),
        ),
        default_setting=SettingOut(
            bulk_exclusion=default.bulk_exclusion,
            convenience_store=default.convenience_store,
            exclude_stale=default.exclude_stale,
            floor_unknown=default.floor_unknown,
        ),
        base_rates=[bucket_out(rate) for rate in bucket_rates(cohort)],
        logit=_main_logit(frame, fits[default]),
        by_sigungu=_by_sigungu(frame, sigungu_labels, cluster=True),
        out_of_time=_out_of_time(frame),
        sensitivity=sensitivity,
        robustness=judge(results),
        by_floor_scale=scales,
        by_floor_scale_full_history=by_floor_scale(cohort, scale_full_history(records, as_of)),
        floor_record_count=_floor_record_count(cohort, floor_record_count(records)),
        single_with_open_neighbor=_single_with_open_neighbor(
            cohort, scale, has_open_neighbor(records, as_of)
        ),
        by_attribute=by_attribute(cohort),
        by_region=None
        if region_codes is None
        else region_rates(cohort, scale, holds, region_codes),
        by_biz_category=None
        if region_codes is None
        else biz_category_stats(
            rate_cohort(records, as_of, scale, holds),
            survival_cohort(records, as_of, scale, holds),
            excluded_scales(holds),
        ),
    )
    return Computation(METHOD_VERSION, FOOD3, SINCE, last_opened, card, rates)


def compute_w0(general_records: pd.DataFrame) -> Computation:
    """method_version `w0`: 일반음식점, W0 층키·층 파서·일괄 폐업 정의 (docs/10 §7.4)."""
    cohort = build_cohort(w0.prepare(general_records), w0.SETTING, w0.LAST_OPENED, w0=True)
    frame = model_frame(cohort)
    card = ModelCardPayload(
        data=DataOut(
            snapshot_label=w0.AS_OF.strftime("%Y-%m"),
            license_group=w0.LICENSE_GROUP,
            as_of=w0.AS_OF,
            cohort_from=SINCE,
            cohort_to=w0.LAST_OPENED,
            n=len(cohort),
            event_rate=_event_rate(cohort),
        ),
        default_setting=None,
        base_rates=[bucket_out(rate) for rate in bucket_rates(cohort)],
        logit=_main_logit(frame, fit_logit(frame)),
        by_sigungu=_by_sigungu(frame, {}, cluster=False),
        out_of_time=_out_of_time(frame),
        sensitivity=None,
        robustness=None,
        by_floor_scale=None,
        by_floor_scale_full_history=None,
        floor_record_count=None,
        single_with_open_neighbor=None,
        by_attribute=None,
    )
    return Computation(
        w0.METHOD_VERSION,
        w0.LICENSE_GROUP,
        SINCE,
        w0.LAST_OPENED,
        card,
        _scope_rates(cohort, by_sigungu=False),
    )
