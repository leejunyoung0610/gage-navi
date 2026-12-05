/**
 * 층 연대기 그림 배치 (docs/40 §4.4-2, T-108). 상호·날짜는 모두 가상 예시다.
 */
import { describe, expect, it } from "vitest";

import { buildChronicle, laneSize } from "@/lib/chronicle";
import type { TimelineRecord } from "@/lib/timeline";

import { registryKind } from "./license-kinds";

const AS_OF = "2026-11-01"; // 가상 예시 기준일

let nextId = 1;
const rec = (
  opened_on: string | null,
  closed_on: string | null,
  overrides: Partial<TimelineRecord> = {},
): TimelineRecord => ({
  record_id: nextId++,
  name: "가상가게",
  license_type: "general_restaurant",
  license_kind: registryKind("general_restaurant"),
  biz_category: null,
  opened_on,
  closed_on,
  status: closed_on === null ? "open" : "closed",
  tenure_days: null,
  ho_list: [],
  bulk_closure: false,
  bulk_closure_detail: null,
  ...overrides,
});

describe("buildChronicle", () => {
  it("겹치지 않으면 같은 줄, 겹치면 다음 줄 — 같은 날 폐업·개업은 같은 줄", () => {
    const a = rec("2006-03-01", "2009-08-30");
    const b = rec("2009-08-30", "2013-01-10"); // a가 끝난 날 개업
    const c = rec("2010-05-01", "2011-02-01"); // b와 겹침
    const d = rec("2014-01-01", null); // 앞 줄 모두 끝난 뒤
    const chart = buildChronicle([a, b, c, d], AS_OF)!;
    const lane = (id: number) => chart.bars.find((bar) => bar.recordId === id)?.lane;
    expect([lane(a.record_id), lane(b.record_id), lane(c.record_id), lane(d.record_id)]).toEqual([
      0, 0, 1, 0,
    ]);
    expect(chart.laneCount).toBe(2);
  });

  it("응답 순서와 상관없이 개업일 순으로 줄을 채운다", () => {
    const late = rec("2015-01-01", "2016-01-01");
    const early = rec("2005-01-01", "2020-01-01");
    const chart = buildChronicle([late, early], AS_OF)!;
    expect(chart.bars.find((b) => b.recordId === early.record_id)?.lane).toBe(0);
    expect(chart.bars.find((b) => b.recordId === late.record_id)?.lane).toBe(1);
  });

  it("모양 종류: 영업 중·휴업은 기준일까지, 그 밖은 폐업", () => {
    const open = rec("2020-01-01", null, { status: "open" });
    const suspended = rec("2021-01-01", null, { status: "suspended" });
    const closed = rec("2010-01-01", "2012-01-01");
    const chart = buildChronicle([closed, open, suspended], AS_OF)!;
    const kinds = Object.fromEntries(chart.bars.map((b) => [b.recordId, b.kind]));
    expect(kinds[open.record_id]).toBe("open");
    expect(kinds[suspended.record_id]).toBe("suspended");
    expect(kinds[closed.record_id]).toBe("closed");
    expect(chart.bars.find((b) => b.recordId === open.record_id)?.to).toBe(1);
    expect(chart.counts).toEqual({ open: 1, suspended: 1, closed: 1 });
  });

  it("날짜를 모르는 기록은 그리지 않고 센다", () => {
    const ok = rec("2010-01-01", "2012-01-01");
    const noOpen = rec(null, "2012-01-01");
    const noEnd = rec("2011-01-01", null, { status: "other" });
    const chart = buildChronicle([ok, noOpen, noEnd], AS_OF)!;
    expect(chart.bars.map((b) => b.recordId)).toEqual([ok.record_id]);
    expect(chart.undated).toBe(2);
  });

  it("그릴 기록이 없으면 null", () => {
    expect(buildChronicle([rec(null, null, { status: "closed" })], AS_OF)).toBeNull();
    expect(buildChronicle([], AS_OF)).toBeNull();
  });

  it("축: 첫 개업 연도를 5년 단위로 내린 해부터 기준일까지, 눈금 5년", () => {
    const chart = buildChronicle([rec("2007-06-01", "2009-01-01")], AS_OF)!;
    expect(chart.ticks.map((t) => t.year)).toEqual([2005, 2010, 2015, 2020, 2025]);
    expect(chart.ticks[0]!.at).toBe(0);
    expect(chart.ticks.every((t) => t.at >= 0 && t.at <= 1)).toBe(true);
  });

  it("축이 35년을 넘으면 눈금 10년", () => {
    const chart = buildChronicle([rec("1978-01-01", "1990-01-01")], AS_OF)!;
    expect(chart.ticks.map((t) => t.year)).toEqual([1970, 1980, 1990, 2000, 2010, 2020]);
  });

  it("폐업 처리 몰린 날은 같은 날을 하나로", () => {
    const x = rec("2010-01-01", "2015-03-31", { bulk_closure: true });
    const y = rec("2011-01-01", "2015-03-31", { bulk_closure: true });
    const z = rec("2012-01-01", "2018-06-30", { bulk_closure: true });
    const chart = buildChronicle([x, y, z], AS_OF)!;
    expect(chart.bulkDays.map((d) => d.date)).toEqual(["2015-03-31", "2018-06-30"]);
    expect(chart.bars.filter((b) => b.bulk)).toHaveLength(3);
  });

  it("빈 기간: 첫 개업 뒤 막대가 없는 31일 이상 구간만, 첫 개업 이전은 아니다", () => {
    const chart = buildChronicle(
      [
        rec("2010-01-01", "2012-01-01"),
        rec("2012-01-20", "2014-01-01"), // 19일 틈 — 빈 기간 아님
        rec("2016-01-01", "2018-01-01"), // 2014~2016 빈 기간
        rec("2020-01-01", null), // 2018~2020 빈 기간
      ],
      AS_OF,
    )!;
    expect(chart.gaps).toHaveLength(2);
    const at = (year: number) => chart.ticks.find((t) => t.year === year)!.at;
    expect(chart.gaps[0]!.from).toBeGreaterThan(at(2010));
    expect(chart.gaps.every((g) => g.from < g.to)).toBe(true);
  });

  it("겹친 기록이 빈 기간을 메운다", () => {
    const chart = buildChronicle(
      [rec("2010-01-01", "2020-01-01"), rec("2012-01-01", "2013-01-01"), rec("2019-06-01", null)],
      AS_OF,
    )!;
    expect(chart.gaps).toEqual([]);
  });
});

describe("laneSize", () => {
  it("12줄 이하는 16px, 많으면 얇게(최소 2px)", () => {
    expect(laneSize(1)).toEqual({ height: 16, gap: 6, thin: false });
    expect(laneSize(12)).toEqual({ height: 16, gap: 6, thin: false });
    expect(laneSize(20)).toEqual({ height: 11, gap: 1, thin: false });
    expect(laneSize(30)).toEqual({ height: 7, gap: 1, thin: true }); // 화살표·끝 선 대신 굵기로
    expect(laneSize(194).height).toBe(2);
    expect(laneSize(2370).height).toBe(2);
  });
});
