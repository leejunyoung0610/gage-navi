"""갱신 전후 비교 기록 (T-114). 값은 모두 가상 예시다."""

from app.location.stats.refresh_summary import compare_table, summary_from


def _raw(label: str, n: int, bands: list[str | None]) -> dict[str, object]:
    return {
        "as_of": f"{label}-07",
        "snapshot_ids": "1/2/3",
        "raw_rows": 100,
        "license_records": n,
        "visible_records": n - 1,
        "open_now": 10,
        "parcels": 5,
        "floors": 6,
        "suppressed": 1,
        "corrections": 2,
        "base_rate_rows": 390,
        "card": {
            "data": {"snapshot_label": label, "n": n, "event_rate": "0.3611"},
            "by_floor_scale": {
                "single": {"holds": True},
                "small": {"holds": True},
                "large": {"holds": False},
            },
            "by_region": {
                "seoul": {"rate": "0.3368"},
                "sigungu": [{"n": 500, "band": b} if b else {"n": 10, "band": None} for b in bands],
            },
            "by_biz_category": {"categories": [{}, {}]},
        },
    }


def test_summary_and_table_record_without_thresholds() -> None:
    before = summary_from(_raw("2026-10", 1000, ["lower", "similar", "higher", None]))
    after = summary_from(_raw("2026-12", 1010, ["lower", "lower", "higher", "higher"]))
    assert before["bands"] == "1/1/1/1" and after["bands"] == "2/0/2/0"
    assert before["floor_scales_held"] == "single/small"
    assert before["biz_categories"] == 2
    table = compare_table(before, after, "가상 갱신")
    assert "| 항목 | 실행 전 | 실행 후 | 차이 |" in table  # 갱신·되돌리기 모두에 쓴다
    assert "| `license_record` 행 수 | 1,000 | 1,010 | +10 |" in table
    assert "| 현재 모형 카드 `snapshot_label` | 2026-10 | 2026-12 | 바뀜 |" in table
    assert "| 숨김(`record_suppression`) | 1 | 1 | +0 |" in table
    assert "기준값 없이 기록만" in table
    for word in ("PASS", "FAIL", "pass", "fail", "통과했", "실패했"):
        assert word not in table


def test_no_card() -> None:
    raw = _raw("2026-10", 1, [])
    raw["card"] = None
    summary = summary_from(raw)
    assert summary["card_label"] is None and summary["bands"] is None
