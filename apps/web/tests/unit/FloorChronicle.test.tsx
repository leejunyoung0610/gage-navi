// @vitest-environment jsdom
/**
 * 층 연대기 그림 (docs/40 §4.4-2, T-108 수용 기준 "영업 중·폐업·몰린 날이 글자나 모양으로도 구분").
 * 상호·날짜는 모두 가상 예시다.
 */
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { FloorChronicle } from "@/components/FloorChronicle";
import { recentFirst, type TimelineRecord } from "@/lib/timeline";

import { registryKind } from "./license-kinds";

afterEach(cleanup);

const AS_OF = "2026-11-01"; // 가상 예시

let nextId = 1;
const rec = (overrides: Partial<TimelineRecord>): TimelineRecord => ({
  record_id: nextId++,
  name: "가상가게",
  license_type: "general_restaurant",
  license_kind: registryKind("general_restaurant"),
  biz_category: null,
  opened_on: "2010-01-01",
  closed_on: "2012-01-01",
  status: "closed",
  tenure_days: null,
  ho_list: [],
  bulk_closure: false,
  bulk_closure_detail: null,
  ...overrides,
});

describe("FloorChronicle", () => {
  it("영업 중은 화살표, 폐업은 끝 선, 휴업은 점선 — 범례에 모양과 글자", () => {
    const { container } = render(
      <FloorChronicle
        history={[
          rec({}),
          rec({ opened_on: "2013-01-01", closed_on: "2015-06-30", bulk_closure: true }),
          rec({ opened_on: "2018-01-01", closed_on: null, status: "open" }),
          rec({ opened_on: "2019-01-01", closed_on: null, status: "suspended" }),
        ]}
        dataAsOf={AS_OF}
      />,
    );
    const d = (kind: string) => container.querySelector(`[data-kind="${kind}"]`)!.getAttribute("d");
    expect(d("open")).toMatch(/^M[\d.]+ \d+h[\d.]+v16h-[\d.]+z$/); // 막대 1개
    expect(d("closed")?.match(/M/g)).toHaveLength(2);
    expect(screen.getAllByTestId("chronicle-arrow")).toHaveLength(1); // 영업 중 화살표
    expect(screen.getAllByTestId("chronicle-arrow")[0]!.getAttribute("style")).toContain("polygon");
    expect(screen.getByTestId("chronicle-end").getAttribute("d")?.match(/M/g)).toHaveLength(2); // 폐업 끝 선
    expect(
      container.querySelector('[data-kind="suspended"]')!.getAttribute("stroke-dasharray"),
    ).toBe("3 2"); // 휴업 점선
    expect(screen.getAllByTestId("chronicle-bulk")).toHaveLength(1);
    expect(screen.getAllByTestId("chronicle-bulk")[0]!.textContent).toBe("▼");
    const text = container.textContent ?? "";
    for (const label of [
      "영업 중(화살표)",
      "폐업(끝 선)",
      "휴업(점선)",
      "폐업 처리 몰린 날",
      "빈 기간",
    ]) {
      expect(text).toContain(label);
    }
    expect(text).toContain("지금");
    expect(screen.getByRole("img").getAttribute("aria-label")).toBe(
      "기록 4건의 영업 기간 그림이에요. 영업 중 1건, 휴업 1건, 폐업 2건, 폐업 처리 몰린 날 1일.",
    );
    // 2012.01~2013.01, 2015.06~2018.01 빈 기간
    expect(screen.getAllByTestId("chronicle-gap")).toHaveLength(2);
  });

  it("휴업 기록이 없으면 범례·요약 문장에서 휴업을 뺀다 (원천 영업상태는 영업·폐업뿐)", () => {
    const { container } = render(
      <FloorChronicle
        history={[rec({}), rec({ opened_on: "2018-01-01", closed_on: null, status: "open" })]}
        dataAsOf={AS_OF}
      />,
    );
    expect(container.textContent).not.toContain("휴업");
    expect(screen.getByRole("img").getAttribute("aria-label")).toBe(
      "기록 2건의 영업 기간 그림이에요. 영업 중 1건, 폐업 1건, 폐업 처리 몰린 날 0일.",
    );
  });

  it("줄이 많아 얇으면 화살표·끝 선 대신 폐업 막대를 더 얇게", () => {
    // 모두 겹치는 기록 40건 → 40줄
    const history = Array.from({ length: 40 }, (_, i) =>
      rec({
        opened_on: "2010-01-01",
        closed_on: i % 2 ? "2020-01-01" : null,
        status: i % 2 ? "closed" : "open",
      }),
    );
    const { container } = render(<FloorChronicle history={history} dataAsOf={AS_OF} />);
    const heights = (kind: string) =>
      [
        ...container
          .querySelector(`[data-kind="${kind}"]`)!
          .getAttribute("d")!
          .matchAll(/v(\d+)/g),
      ].map((m) => Number(m[1]));
    expect(screen.queryByTestId("chronicle-arrow")).toBeNull();
    expect(screen.queryByTestId("chronicle-end")).toBeNull();
    expect(heights("open")).toHaveLength(20);
    expect(Math.max(...heights("closed"))).toBeLessThan(Math.min(...heights("open")));
  });

  it("날짜 모르는 기록은 그림 아래 건수, 그릴 기록이 없으면 아무것도 없다", () => {
    render(
      <FloorChronicle
        history={[rec({}), rec({ opened_on: null }), rec({ closed_on: null, status: "other" })]}
        dataAsOf={AS_OF}
      />,
    );
    expect(screen.getByText("날짜를 알 수 없는 기록 2건은 그림에 없어요.")).toBeTruthy();
    cleanup();
    const { container } = render(
      <FloorChronicle history={[rec({ opened_on: null })]} dataAsOf={AS_OF} />,
    );
    expect(container.innerHTML).toBe("");
  });
});

describe("recentFirst", () => {
  it("개업일 내림차순, 개업일 미상은 맨 뒤, 같은 날은 응답 순서", () => {
    const a = rec({ opened_on: "2010-01-01" });
    const b = rec({ opened_on: null });
    const c = rec({ opened_on: "2020-05-01" });
    const d = rec({ opened_on: "2010-01-01" });
    expect(recentFirst([a, b, c, d]).map((r) => r.record_id)).toEqual([
      c.record_id,
      a.record_id,
      d.record_id,
      b.record_id,
    ]);
  });
});
