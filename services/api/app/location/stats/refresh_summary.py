"""갱신 전후 비교 기록 (T-114, docs/runbooks/monthly-refresh.md). 순수 계산만 한다.

갱신 직전과 직후에 같은 값들을 한 번씩 찍어(JSON) 나란히 비교 표로 남긴다.
**통과·실패 기준값은 없다** — 기록만 한다(2026-12-03 사용자 결정).
값은 현재 스냅샷·현재 모형 카드(app/core/snapshot.py) 기준이다.
"""

from collections import Counter
from typing import Any

# 표에 싣는 순서와 이름 (키는 `summary_from`이 만든 dict의 키)
ROWS: tuple[tuple[str, str], ...] = (
    ("as_of", "데이터 기준일"),
    ("snapshot_ids", "현재 스냅샷(종류별 id)"),
    ("raw_rows", "원본 행 수(현재 스냅샷 파일 합)"),
    ("license_records", "`license_record` 행 수"),
    ("visible_records", "이력에 보이는 기록 `H`"),
    ("open_now", "`H` 중 영업 중"),
    ("parcels", "필지(`parcel`)"),
    ("floors", "층(`floor_summary`)"),
    ("suppressed", "숨김(`record_suppression`)"),
    ("corrections", "정정 요청(`correction_request`)"),
    ("card_label", "현재 모형 카드 `snapshot_label`"),
    ("cohort_n", "기본 설정 코호트 n"),
    ("event_rate", "서울 3년 내 폐업률(기본 설정)"),
    ("floor_scales_held", "판정 유지 층 규모"),
    ("region_seoul_rate", "구별 지표 서울 p̂(규모 제외)"),
    ("bands", "구 색 구간(낮음/비슷함/높음/표본 부족)"),
    ("biz_categories", "업종 수(모형 카드)"),
    ("base_rate_rows", "`base_rate` 행 수(현재 카드 달)"),
)


def summary_from(raw: dict[str, Any]) -> dict[str, Any]:
    """DB에서 읽은 값(`raw`)을 표에 쓸 값으로. `card`는 모형 카드 payload(dict) 또는 `None`."""
    card = raw.get("card")
    out: dict[str, Any] = {key: raw.get(key) for key, _ in ROWS if key in raw}
    out["card_label"] = None
    for key in ("cohort_n", "event_rate", "floor_scales_held", "region_seoul_rate", "bands"):
        out[key] = None
    out["biz_categories"] = None
    if card is not None:
        data = card.get("data", {})
        out["card_label"] = data.get("snapshot_label")
        out["cohort_n"] = data.get("n")
        out["event_rate"] = data.get("event_rate")
        scales = card.get("by_floor_scale") or {}
        out["floor_scales_held"] = "/".join(
            name for name in ("single", "small", "large") if (scales.get(name) or {}).get("holds")
        )
        region = card.get("by_region")
        if region is not None:
            out["region_seoul_rate"] = region["seoul"]["rate"]
            tally = Counter(
                row["band"] if row["n"] >= 200 and row["band"] else "insufficient"
                for row in region["sigungu"]
            )
            out["bands"] = "/".join(
                str(tally.get(name, 0)) for name in ("lower", "similar", "higher", "insufficient")
            )
        biz = card.get("by_biz_category")
        if biz is not None:
            out["biz_categories"] = len(biz["categories"])
    return out


def _cell(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


def _diff(before: Any, after: Any) -> str:
    if isinstance(before, int) and isinstance(after, int) and not isinstance(before, bool):
        return f"{after - before:+,}"
    return "같음" if before == after else "바뀜"


def compare_table(before: dict[str, Any], after: dict[str, Any], title: str) -> str:
    lines = [
        f"## {title}",
        "",
        "통과·실패 기준값 없이 기록만 해요(docs/runbooks/monthly-refresh.md).",
        "",
        "| 항목 | 실행 전 | 실행 후 | 차이 |",
        "|---|---|---|---|",
    ]
    for key, label in ROWS:
        b, a = before.get(key), after.get(key)
        lines.append(f"| {label} | {_cell(b)} | {_cell(a)} | {_diff(b, a)} |")
    return "\n".join(lines) + "\n"
