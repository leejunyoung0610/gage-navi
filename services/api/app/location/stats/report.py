"""기준율·민감도 리포트 (`reports/base_rates.md`, docs/10 §7.3). 모형 카드에서 글만 만든다."""

from decimal import Decimal

from app.location.history.build import SCALES
from app.location.stats.base_rate import MIN_DISPLAY_N
from app.location.stats.card import (
    LICENSE_TYPES,
    BucketOut,
    FloorScaleOut,
    ModelCardPayload,
    ScaleResult,
    SettingResult,
    failure_detail,
)

AXIS_LABELS = {
    "bulk_exclusion": "급증일",
    "convenience_store": "편의점",
    "exclude_stale": "신고 지연",
    "floor_unknown": "층 미상",
}
VALUE_LABELS = {
    ("bulk_exclusion", "none"): "제외 없음",
    ("bulk_exclusion", "surge_rule"): "새 규칙",
    ("bulk_exclusion", "w0_citywide_100"): "W0 정의(서울 전체 하루 100건)",
    ("convenience_store", "excluded"): "제외",
    ("convenience_store", "included"): "포함",
    ("exclude_stale", "none"): "제외 없음",
    ("exclude_stale", "same_ho"): "같은 호만 제외",
    ("exclude_stale", "same_ho_or_area"): "같은 호 또는 면적 제외",
    ("floor_unknown", "all"): "전체",
    (
        "floor_unknown",
        "exclude_parcels_with_floorless_closure",
    ): "층 미상 폐업 기록이 있는 필지 제외",
}


SCALE_LABELS = {"single": "단독(1)", "small": "소형 복수(2~9)", "large": "대형(10+)"}
LICENSE_LABELS = {
    "general_restaurant": "일반음식점",
    "rest_restaurant": "휴게음식점",
    "bakery": "제과점영업",
}
# 판정이 깨진 규모의 화면 문구 (docs/40 §4.4)
HIDDEN_MESSAGE = (
    "이 정도 규모의 층에서는 과거 폐업 횟수와 폐업률의 관계가 검증 기준을 통과하지 못했어요"
)
_SUBSET_HEADER = [
    "| {name} | n | 3년 내 폐업률 | 0 버킷 | 4+ 버킷 | 4+ n | 1회당 OR (95%) | OR에 쓴 n |"
    " (a) | (b) |",
    "|---|---|---|---|---|---|---|---|---|---|",
]


def _pct(value: Decimal | float) -> str:
    return f"{Decimal(str(value)) * 100:.2f}%"


def _rate(bucket: BucketOut | None) -> str:
    if bucket is None:
        return "—"
    return f"{_pct(bucket.rate)} ({_pct(bucket.ci[0])}~{_pct(bucket.ci[1])})"


def _mark(passed: bool) -> str:
    return "유지" if passed else "**깨짐**"


def _bucket(result: SettingResult | ScaleResult, name: str) -> BucketOut | None:
    return next((bucket for bucket in result.buckets if bucket.bucket == name), None)


def variants(card: ModelCardPayload) -> list[tuple[str, str, SettingResult]]:
    """기본 설정 한 줄 + 한 항목씩 바꾼 설정들."""
    if card.sensitivity is None:
        return []
    rows: list[tuple[str, str, SettingResult]] = []
    for axis in AXIS_LABELS:
        for value, result in getattr(card.sensitivity, axis):
            if not result.is_default:
                rows.append((AXIS_LABELS[axis], VALUE_LABELS[(axis, value)], result))
            elif not rows or not rows[0][2].is_default:
                rows.insert(0, ("기본", "(기본 설정)", result))
    return rows


def _odds(result: SettingResult | ScaleResult) -> str:
    logit = result.logit
    if logit is None:
        return "적합 실패"
    return f"{logit.or_per_prior:.3f} ({logit.ci[0]:.3f}~{logit.ci[1]:.3f})"


def _subset_row(label: str, result: SettingResult | ScaleResult) -> str:
    four = _bucket(result, "4+")
    return (
        f"| {label} | {result.n:,} | {_pct(result.event_rate)} | {_rate(_bucket(result, '0'))} |"
        f" {_rate(four)} | {'—' if four is None else f'{four.n:,}'} | {_odds(result)} |"
        f" {'—' if result.logit is None else f'{result.logit.n:,}'} |"
        f" {_mark(result.criterion_a)} | {_mark(result.criterion_b)} |"
    )


def scale_failures(scales: FloorScaleOut) -> list[str]:
    """깨진 규모마다: 어느 규모에서 (a)·(b) 중 무엇이 어떤 값으로 깨졌는가."""
    lines = []
    for name in SCALES:
        result: ScaleResult = getattr(scales, name)
        for criterion, passed in (("a", result.criterion_a), ("b", result.criterion_b)):
            if not passed:
                lines.append(
                    f"{SCALE_LABELS[name]}, ({criterion}): {failure_detail(result, criterion)}"
                )
    return lines


def _floor_scale_lines(card: ModelCardPayload) -> list[str]:
    scales, full = card.by_floor_scale, card.by_floor_scale_full_history
    if scales is None or full is None:
        return []
    lines = ["", "## 층 규모별 (기본 설정, 개업일까지의 이력으로 센 규모)", ""]
    lines.append(
        "층 규모 = 그 층에서 동시에 영업한(겹침 30일 초과) 최대 점포 수. 규모마다 (a)(b)를 다시"
        " 적용한다(docs/10 §7.2·§7.3)."
    )
    lines += ["", *(line.format(name="층 규모") for line in _SUBSET_HEADER)]
    lines += [_subset_row(SCALE_LABELS[name], getattr(scales, name)) for name in SCALES]
    lines += [
        "",
        '"OR에 쓴 n"이 n보다 작은 것은 로지스틱 표본이 코호트 중 면적이 0보다 크고 시군구가 있는'
        " 기록이기 때문이다(docs/10 §7.3). 버킷 기준율은 면적 조건 없이 n 전체로 낸다. 빠진 기록: "
        + ", ".join(f"{SCALE_LABELS[name]} {_dropped(getattr(scales, name))}" for name in SCALES)
        + ".",
    ]
    failures = scale_failures(scales)
    lines.append("")
    if failures:
        lines.append(
            "**깨진 규모가 있다. 그 규모의 기준율은 `base_rate`에 쓰지 않았고, 화면은 카드 대신"
            f' "{HIDDEN_MESSAGE}"를 표시한다.**'
        )
        lines += [f"- {failure}" for failure in failures]
    else:
        lines.append("세 규모 모두 (a)(b)가 유지됐다. 규모별 기준율을 저장했다.")
    lines += [
        "",
        "| 층 규모 | 과거 폐업 | n | 3년 내 폐업 | 비율 | Wilson 95% |",
        "|---|---|---|---|---|---|",
    ]
    for name in SCALES:
        lines += [
            f"| {SCALE_LABELS[name]} | {b.bucket} | {b.n:,} | {b.events:,} | {_pct(b.rate)} |"
            f" {_pct(b.ci[0])}~{_pct(b.ci[1])} |"
            for b in getattr(scales, name).buckets
        ]

    lines += ["", "## 비교: 전체 이력 기준 층 규모 (판정·화면에 쓰지 않는다)", ""]
    lines.append(
        "같은 코호트를 기준일까지의 전체 이력(개업일 뒤의 일 포함)으로 센 규모로 나눈 값."
        " 미래 정보를 넣으면 숫자가 얼마나 달라지는지 본다."
    )
    lines += ["", *(line.format(name="층 규모") for line in _SUBSET_HEADER)]
    lines += [_subset_row(SCALE_LABELS[name], getattr(full, name)) for name in SCALES]
    lines += [
        "",
        "| 층 규모 | n: 개업일까지 → 전체 이력 | 0 버킷: 개업일까지 → 전체 이력 |"
        " 4+ 버킷: 개업일까지 → 전체 이력 | 4+ n: 개업일까지 → 전체 이력 |",
        "|---|---|---|---|---|",
    ]
    for name in SCALES:
        ours, theirs = getattr(scales, name), getattr(full, name)
        cells = [f"{ours.n:,} → {theirs.n:,}"]
        for bucket in ("0", "4+"):
            a, b = _bucket(ours, bucket), _bucket(theirs, bucket)
            if a is None or b is None:
                cells.append("—")
            else:
                cells.append(f"{_pct(a.rate)} → {_pct(b.rate)} ({(b.rate - a.rate) * 100:+.2f}%p)")
        a, b = _bucket(ours, "4+"), _bucket(theirs, "4+")
        cells.append(f"{a.n if a else 0:,} → {b.n if b else 0:,}")
        lines.append(f"| {SCALE_LABELS[name]} | " + " | ".join(cells) + " |")
    return lines


def _dropped(result: SettingResult | ScaleResult) -> str:
    if result.logit is None or not result.n:
        return "—"
    gone = result.n - result.logit.n
    return f"{gone:,}건({_pct(Decimal(gone) / Decimal(result.n))})"


def _neighbor_lines(card: ModelCardPayload) -> list[str]:
    reference, scales = card.single_with_open_neighbor, card.by_floor_scale
    if reference is None or scales is None:
        return []
    lines = [
        "",
        "## 사후 참고(판정 불변): 단독으로 분류됐지만 개업일에 다른 점포가 영업 중이던 기록",
        "",
        "층 규모는 개업일에서 기간을 잘라 세므로, 가게 1곳이 영업 중인 층(둘이 30일 넘게 겹친 적"
        ' 없음)에 새로 연 가게는 단독(1)이다. "개업일에 영업 중인 다른 점포" = 같은 층의 다른'
        " 기록 중"
        " `개업일 < 이 가게의 개업일 < 끝`(끝 = 폐업일, 영업 중이면 기준일)인 것. **결과를 본 뒤에"
        " 더한 참고값이다. 층 규모 정의·판정·저장·화면은 바꾸지 않는다.**",
        "",
        f"- 단독 {reference.single_n:,}건 중 개업일에 영업 중인 다른 점포가 있던 기록:"
        f" {reference.with_open_neighbor_n:,}건 ({_pct(reference.share)})",
        "",
        *(line.format(name="단독") for line in _SUBSET_HEADER),
        _subset_row("전체 (판정에 쓴 값)", scales.single),
        _subset_row("그 기록을 뺀 단독 (사후 참고)", reference.without_open_neighbor),
    ]
    return lines


def _limit_lines(card: ModelCardPayload) -> list[str]:
    scales = card.by_floor_scale
    if scales is None:
        return []
    lines = ["", "## 한계", ""]
    large, four = scales.large, _bucket(scales.large, "4+")
    share = (
        ""
        if four is None or not large.n
        else f" 대형 코호트 {large.n:,}건 중 {four.n:,}건"
        f"({_pct(Decimal(four.n) / Decimal(large.n))})이 `4+` 버킷이다."
    )
    lines += [
        '- 대형 층은 과거 폐업 횟수의 범위가 넓어 "1회당 OR"이 관계를 잘 담지 못할 수 있다'
        f"(로지스틱은 과거 폐업 횟수를 5에서 자른다).{share}"
        " **결과를 본 뒤 모형을 바꿔 판정을 다시 하지는 않는다.**",
        "- 급증일 폐업·신고 지연 의심 기록의 폐업일은 실제보다 늦을 수 있고, 그만큼 동시에 영업한"
        " 점포 수가 크게 세어질 수 있다(docs/10 §7.2).",
    ]
    return lines


def _reference_lines(card: ModelCardPayload) -> list[str]:
    lines: list[str] = _neighbor_lines(card)
    if card.sensitivity is not None:
        lines += ["", "## 참고: 인허가 종류별 (판정에 넣지 않는다)", ""]
        lines += [line.format(name="인허가 종류") for line in _SUBSET_HEADER]
        lines += [
            _subset_row(LICENSE_LABELS[kind], getattr(card.sensitivity.license_type, kind))
            for kind in LICENSE_TYPES
        ]
    if card.floor_record_count is not None:
        rows = card.floor_record_count.four_plus
        total = sum(row.n for row in rows)
        lines += ["", "## 참고: 4+ 버킷을 층의 기록 수로 나누면 (기본 설정)", ""]
        lines.append(
            "층의 기록 수 = 그 층키의 이력에 보이는 기록 수(`floor_summary.record_count`)."
        )
        lines += [
            "",
            "| 층의 기록 수 | 4+ n | 4+ 중 비중 | 3년 내 폐업 | 비율 |",
            "|---|---|---|---|---|",
        ]
        lines += [
            f"| {row.range} | {row.n:,} | {_pct(Decimal(row.n) / Decimal(total))} |"
            f" {row.events:,} | {_pct(row.rate)} |"
            for row in rows
        ]
    return lines


ATTRIBUTE_AXES = (("floor_position", "층 위치"), ("area_band", "면적대"), ("open_year", "개업연도"))
GROUP_LABELS = {
    "basement": "지하",
    "ground": "1층",
    "upper": "2층 이상",
    "other": "그 밖(옥상 등)",
    "unknown": "면적 미상",
    "lt10": "10평 미만",
    "10-20": "10평 이상 20평 미만",
    "20-30": "20평 이상 30평 미만",
    "30-50": "30평 이상 50평 미만",
    "50+": "50평 이상",
}


def _attribute_lines(card: ModelCardPayload) -> list[str]:
    attrs = card.by_attribute
    if attrs is None:
        return []
    lines = [
        "",
        "## 속성별 3년 내 폐업률 (기본 설정, 서울 전체, 판정 밖)",
        "",
        "기준율과 같은 코호트를 속성 하나씩으로 나눈 단순 비율. 다른 속성은 통제하지 않았다."
        f" 면적대 경계는 계산 전에 정했다(docs/10 §7.3). 화면은 n < {MIN_DISPLAY_N}인 그룹을"
        " 숨긴다. 개업연도의 마지막 해는 코호트 마지막 개업일"
        f"({card.data.cohort_to.isoformat()})까지만 들어 있다.",
        "",
        "| 축 | 그룹 | n | 3년 내 폐업 | 비율 | Wilson 95% |",
        "|---|---|---|---|---|---|",
    ]
    detail = attrs.area_unknown
    if detail is not None:
        lines[5:5] = [
            f"면적 미상 {detail.n:,}건 = `area_m2` NULL {detail.area_null:,}건 + 0 이하"
            f" {detail.area_zero_or_less:,}건. 그중 개업 후 30일 안에 폐업"
            f" {detail.closed_within_30_days:,}건({_pct(detail.closed_within_30_days_share)})."
            " 화면은 면적 미상을 차트에서 빼고 표에만 둔다(결과를 본 뒤 결정 2026-12-02,"
            " docs/10 §7.3).",
            "",
        ]
    for key, label in ATTRIBUTE_AXES:
        for group in getattr(attrs, key):
            lines.append(
                f"| {label} | {GROUP_LABELS.get(group.group, group.group)} | {group.n:,} |"
                f" {group.events:,} | {_pct(group.rate)} |"
                f" {_pct(group.ci[0])}~{_pct(group.ci[1])} |"
            )
    return lines


def render(card: ModelCardPayload, method_version: str, saved: bool) -> str:
    data = card.data
    lines = [
        "# 기준율·민감도 리포트 (T-019, T-019b)",
        "",
        "`python -m jobs.compute_base_rates`가 만든다. 정의와 판정 기준은 docs/10 §7.2·§7.3.",
        "",
        f"- method_version `{method_version}`, 스냅샷 `{data.snapshot_label}`, 기준일 {data.as_of}",
        f"- 코호트: {data.cohort_from} ~ {data.cohort_to} 개업, {data.n:,}건,"
        f" 3년 내 폐업률 {_pct(data.event_rate)}",
    ]
    if card.default_setting is not None:
        setting = card.default_setting
        lines.append(
            "- 기본 설정: "
            + ", ".join(
                f"{AXIS_LABELS[axis]} = {VALUE_LABELS[(axis, getattr(setting, axis))]}"
                for axis in AXIS_LABELS
            )
        )
    if card.robustness is not None:
        lines += ["", "## 판정", ""]
        if card.robustness.holds:
            lines.append("모든 설정에서 (a)(b)가 유지됐다. 기본 설정의 기준율을 저장했다.")
        else:
            lines.append("**깨진 설정이 있다. `base_rate`·`model_card`를 쓰지 않았다.**")
            lines += [
                f"- {failure.axis} = {failure.value}, ({failure.criterion}): {failure.detail}"
                for failure in card.robustness.failures
            ]
        if card.robustness.holds != saved:
            lines.append(f"(저장 여부: {saved})")

    lines += ["", "## 기본 설정의 기준율 (서울 전체)", ""]
    lines += ["| 과거 폐업 | n | 3년 내 폐업 | 비율 | Wilson 95% |", "|---|---|---|---|---|"]
    lines += [
        f"| {b.bucket} | {b.n:,} | {b.events:,} | {_pct(b.rate)} |"
        f" {_pct(b.ci[0])}~{_pct(b.ci[1])} |"
        for b in card.base_rates
    ]

    rows = variants(card)
    if rows:
        base = _bucket(rows[0][2], "4+")
        lines += ["", "## 설정별 결과 (기본에서 한 항목씩)", ""]
        lines += [
            "| 축 | 설정 | n | 0 버킷 | 4+ 버킷 | 1회당 OR (95%) | (a) | (b) |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for axis, label, result in rows:
            logit = result.logit
            odds = (
                "적합 실패"
                if logit is None
                else f"{logit.or_per_prior:.3f} ({logit.ci[0]:.3f}~{logit.ci[1]:.3f})"
            )
            lines.append(
                f"| {axis} | {label} | {result.n:,} | {_rate(_bucket(result, '0'))} |"
                f" {_rate(_bucket(result, '4+'))} | {odds} | {_mark(result.criterion_a)} |"
                f" {_mark(result.criterion_b)} |"
            )
        lines += ["", "## 4+ 버킷 폐업률이 설정마다 움직인 폭", ""]
        lines += [
            "| 축 | 설정 | 4+ n | 4+ 폐업률 | Wilson 95% | 기본 대비 | 0 버킷 | 4+ − 0 |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for axis, label, result in rows:
            four, zero = _bucket(result, "4+"), _bucket(result, "0")
            if four is None or zero is None or base is None:
                lines.append(f"| {axis} | {label} | — | — | — | — | — | — |")
                continue
            lines.append(
                f"| {axis} | {label} | {four.n:,} | {_pct(four.rate)} |"
                f" {_pct(four.ci[0])}~{_pct(four.ci[1])} |"
                f" {(four.rate - base.rate) * 100:+.2f}%p | {_pct(zero.rate)} |"
                f" {(four.rate - zero.rate) * 100:+.2f}%p |"
            )
        fours = [b.rate for b in (_bucket(result, "4+") for _, _, result in rows) if b is not None]
        if fours:
            lines += [
                "",
                f"4+ 버킷 폐업률의 범위: {_pct(min(fours))} ~ {_pct(max(fours))}"
                f" (폭 {(max(fours) - min(fours)) * 100:.2f}%p)",
            ]

    if card.sensitivity is not None:
        censored = card.sensitivity.bulk_as_censored
        lines += ["", "## 참고: 급증일 폐업을 중도절단으로 (판정에 넣지 않는다)", ""]
        lines.append(
            f"기본 설정에서 급증일 폐업 기록을 코호트에 두고({censored.n:,}건) 그 폐업을"
            " 중도절단으로 본 Kaplan–Meier 1,095일 내 폐업 비율."
        )
        lines += [
            "",
            "| 과거 폐업 | n | 중도절단 | 비율 | 95% (Greenwood) |",
            "|---|---|---|---|---|",
        ]
        lines += [
            f"| {b.bucket} | {b.n:,} | {b.censored:,} | {_pct(b.rate)} |"
            f" {_pct(b.ci[0])}~{_pct(b.ci[1])} |"
            for b in censored.buckets
        ]

    lines += _floor_scale_lines(card)
    lines += _attribute_lines(card)
    lines += _reference_lines(card)
    lines += _limit_lines(card)

    lines += ["", "## 로지스틱 (기본 설정)", ""]
    if card.logit is None:
        lines.append("적합 실패.")
    else:
        logit = card.logit
        lines += [
            f"- 사양: `{logit.spec}`, 표준오차: {logit.se}, n = {logit.n:,}",
            f"- 과거 폐업 1회당 OR {logit.or_per_prior:.3f}"
            f" ({logit.ci[0]:.3f}~{logit.ci[1]:.3f}), p = {logit.p:.1e}",
        ]
        other = logit.with_other_floor_control
        if other is not None:
            lines.append(
                f"- 같은 필지 다른 층 폐업 통제: OR {other.or_per_prior:.3f}"
                f" ({other.ci[0]:.3f}~{other.ci[1]:.3f}), 다른 층 폐업 1회당 OR"
                f" {other.or_other_floor:.3f}"
            )
    if card.out_of_time is not None:
        oot = card.out_of_time
        lines.append(
            f"- 시간 외 검증({oot.train} 학습 → {oot.test} 개업): AUC {oot.auc_base:.4f} →"
            f" {oot.auc_with_prior:.4f} (과거 폐업 횟수를 더했을 때)"
        )
    if card.by_sigungu:
        fitted = [item for item in card.by_sigungu if item.or_ is not None and item.ci is not None]
        above = sum(1 for item in fitted if item.ci is not None and item.ci[0] > 1)
        below = sum(1 for item in fitted if item.ci is not None and item.ci[1] < 1)
        lines += [
            "",
            "## 시군구별 (구마다 따로 적합)",
            "",
            f"{len(card.by_sigungu)}곳 중 OR > 1: "
            f"{sum(1 for item in fitted if item.or_ is not None and item.or_ > 1)}곳,"
            f" 95% 구간 하한 > 1: {above}곳, 상한 < 1: {below}곳.",
            "",
            "| 시군구 | n | OR | 95% |",
            "|---|---|---|---|",
        ]
        for item in sorted(card.by_sigungu, key=lambda item: (item.or_ is None, item.or_ or 0)):
            if item.or_ is None or item.ci is None:
                lines.append(f"| {item.sigungu} | {item.n:,} | 적합 실패 | — |")
            else:
                lines.append(
                    f"| {item.sigungu} | {item.n:,} | {item.or_:.3f} |"
                    f" {item.ci[0]:.3f}~{item.ci[1]:.3f} |"
                )
    return "\n".join(lines) + "\n"
