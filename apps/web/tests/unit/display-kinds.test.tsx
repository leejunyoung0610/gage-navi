// @vitest-environment jsdom
/**
 * 새 업종(표시 전용 종류)의 화면 (T-111 화면 PR — docs/40 §4.4·§13.3).
 *
 * - 미용업·이용업·PC방 기록이 타임라인·연대기·"이 층 기록의 업종"·건물 단면에 업종 이름·그룹과 함께 보인다
 * - 등록취소·전출(`status = 'other'`)은 응답 `status_label`로 쓰고 폐업으로 세지 않는다
 * - 기준율 그룹 기록이 없는 층은 기준율 카드 대신 숨김 문구, 카드에는 "음식점·제과점 기록 기준"
 *
 * 업종 이름·그룹·모양은 응답처럼 저장소 등록표에서 만든다(`kindsFor` — 웹 소스에는 업종 상수가 없다).
 * 상호·날짜·비율은 모두 가상 예시다.
 */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { BASE_RATE_TEXT, BaseRateCard } from "@/components/BaseRateCard";
import { BuildingSection } from "@/components/BuildingSection";
import { FloorBizCounts } from "@/components/FloorBizCounts";
import { FloorChronicle } from "@/components/FloorChronicle";
import { FLOOR_KINDS_TITLE, FloorKinds } from "@/components/FloorKinds";
import { FloorTimeline } from "@/components/FloorTimeline";
import { GroupMark } from "@/components/GroupMark";
import { buildChronicle } from "@/lib/chronicle";
import { baseRateBasis, countKinds, groupCount, kindSourceNamesText } from "@/lib/kinds";
import type { BaseRate } from "@/lib/place";
import { recordPeriod, statusBadge, type TimelineRecord } from "@/lib/timeline";

import { kindsFor, registryKinds } from "./license-kinds";

afterEach(cleanup);

const AS_OF = "2026-11-01"; // 가상 예시 기준일
const FOOD3 = ["general_restaurant", "rest_restaurant", "bakery"];
const BASE_RATE_KINDS = kindsFor(FOOD3); // 응답 `base_rate_kinds`와 같은 값(등록표 food3)

let nextId = 1;
const rec = (overrides: Partial<TimelineRecord> = {}): TimelineRecord => ({
  record_id: nextId++,
  name: "가상가게",
  license_type: "general_restaurant",
  biz_category: "분식",
  opened_on: "2010-01-01",
  closed_on: "2012-01-01",
  status: "closed",
  status_label: null,
  tenure_days: null,
  ho_list: [],
  bulk_closure: false,
  bulk_closure_detail: null,
  stale_suspect: false,
  ...overrides,
});

// 한 층에 식당 하나 + 미용실 하나 + PC방 등록취소·전출 (가상 예시)
const restaurant = () =>
  rec({ name: "가상식당", opened_on: "2015-03-01", closed_on: null, status: "open" });
const salon = () =>
  rec({
    name: "가상미용실",
    license_type: "beauty",
    biz_category: "일반미용업",
    opened_on: "2012-05-01",
    closed_on: "2014-08-31",
  });
const cancelled = (closed_on: string | null = "2011-06-30") =>
  rec({
    name: "가상PC방",
    license_type: "pc_room",
    biz_category: null, // PC방 원천 파일에는 업태가 없다
    opened_on: "2008-01-01",
    closed_on,
    status: "other",
    status_label: "등록취소",
  });
const transferred = () =>
  rec({
    name: "가상PC방2",
    license_type: "pc_room",
    biz_category: null,
    opened_on: "2016-01-01",
    closed_on: "2017-01-01",
    status: "other",
    status_label: "전출",
  });

const kindsOf = (history: readonly TimelineRecord[]) =>
  kindsFor(history.map((record) => record.license_type));

describe("타임라인 — 업종 이름·그룹 배지 (docs/40 §4.4-5)", () => {
  it("그룹이 둘 이상인 목록은 기록마다 '{모양} {그룹 이름}' 배지, 업태 자리는 업태(없으면 업종 화면 이름)", () => {
    const history = [restaurant(), salon(), transferred()];
    render(
      <FloorTimeline history={history} licenseKinds={kindsOf(history)} dataAsOf={AS_OF} label="층 이력" />,
    );
    const [food, beauty, pc] = screen.getAllByRole("listitem") as [HTMLElement, HTMLElement, HTMLElement];
    const badge = (item: HTMLElement) => within(item).getByTestId("group-badge");
    expect(badge(food).textContent).toBe("음식점·제과점");
    expect(badge(beauty).textContent).toBe("미용·이용");
    expect(badge(pc).textContent).toBe("노래방·PC방");
    // 모양은 서버 값(group.shape) — 그룹마다 다르고, 그림은 화면 읽기에서 숨긴다
    const shapes = [food, beauty, pc].map((item) => badge(item).querySelector("svg")!);
    expect(shapes.map((svg) => svg.getAttribute("data-shape"))).toEqual(["circle", "triangle", "diamond"]);
    expect(shapes.every((svg) => svg.getAttribute("aria-hidden") === "true")).toBe(true);
    // 업태 자리: 미용업은 업태, PC방은 업태가 없어 화면 이름 "PC방"(2026-12-08 사용자 결정)
    expect(beauty.textContent).toContain("일반미용업");
    expect(within(pc).getByText("PC방")).toBeTruthy();
    expect(pc.textContent).not.toContain("인터넷컴퓨터게임시설제공업");
    // 종류 코드는 보이지 않는다
    expect(document.body.textContent).not.toMatch(/beauty|pc_room|general_restaurant/);
  }); // prettier-ignore

  it("한 그룹뿐인 목록(식품만·미용만)은 배지를 달지 않는다 — 모든 줄이 같은 배지라서", () => {
    const food = [restaurant(), rec({ license_type: "bakery", biz_category: null })];
    render(<FloorTimeline history={food} licenseKinds={kindsOf(food)} dataAsOf={AS_OF} label="층 이력" />);
    expect(screen.queryAllByTestId("group-badge")).toHaveLength(0);
    expect(screen.getByText("제과점")).toBeTruthy(); // 업태가 없으면 화면 이름 (T-132 그대로)
    cleanup();
    const beauty = [salon(), rec({ license_type: "barber", biz_category: null })];
    render(<FloorTimeline history={beauty} licenseKinds={kindsOf(beauty)} dataAsOf={AS_OF} label="층 이력" />);
    expect(screen.queryAllByTestId("group-badge")).toHaveLength(0);
    expect(screen.getByText("이용업")).toBeTruthy();
  }); // prettier-ignore

  it("접힌 기록까지 보고 정하므로 펼쳐도 배지가 바뀌지 않는다", () => {
    const history = [restaurant(), restaurant(), salon()];
    render(
      <FloorTimeline
        history={history}
        licenseKinds={kindsOf(history)}
        dataAsOf={AS_OF}
        label="층 이력"
        initialCount={2}
      />,
    );
    expect(screen.getAllByTestId("group-badge")).toHaveLength(2); // 보이는 식당 둘에도
    fireEvent.click(screen.getByRole("button", { name: "전체 보기(3건)" }));
    expect(screen.getAllByTestId("group-badge")).toHaveLength(3);
  });

  it("등록취소·전출은 응답 이름을 상태 배지로, 끝 날짜가 없으면 '날짜 미상'", () => {
    const history = [cancelled(null), transferred()];
    render(<FloorTimeline history={history} licenseKinds={kindsOf(history)} dataAsOf={AS_OF} label="층 이력" />);
    const [a, b] = screen.getAllByRole("listitem") as [HTMLElement, HTMLElement];
    expect(within(a).getByText("등록취소")).toBeTruthy();
    expect(a.textContent).toContain("2008.01 – 날짜 미상");
    expect(within(b).getByText("전출")).toBeTruthy();
    expect(b.textContent).toContain("2016.01 – 2017.01 · 1년");
    expect(document.body.textContent).not.toContain("영업 중");
  }); // prettier-ignore

  it("상태 배지 글자: 영업 중·휴업·등록취소·전출, 폐업과 이름 없는 other는 배지 없음", () => {
    expect(statusBadge(rec({ status: "open" }))).toBe("영업 중");
    expect(statusBadge(rec({ status: "suspended" }))).toBe("휴업");
    expect(statusBadge(rec({ status: "other", status_label: "전출" }))).toBe("전출");
    expect(statusBadge(rec({ status: "closed" }))).toBeNull();
    expect(statusBadge(rec({ status: "other", status_label: null }))).toBeNull();
    // 기간 규칙은 그대로: other는 끝 날짜가 없으면 날짜 미상(기준일까지로 보지 않는다)
    expect(recordPeriod(cancelled(null), AS_OF)).toEqual({
      text: "2008.01 – 날짜 미상",
      length: null,
    });
  });
});

describe("연대기 그림 — 등록취소·전출 (docs/40 §4.4-2)", () => {
  it("끝 날짜가 있으면 폐업 모양으로 그리고, 범례·요약 문장에 이름을 따로 쓴다", () => {
    const { container } = render(
      <FloorChronicle history={[restaurant(), salon(), cancelled(), transferred()]} dataAsOf={AS_OF} />,
    );
    // 폐업 모양 막대 3개(미용실 폐업 + 등록취소 + 전출), 끝 선 3개
    expect(container.querySelector('[data-kind="closed"]')!.getAttribute("d")?.match(/M/g)).toHaveLength(3);
    expect(screen.getByTestId("chronicle-end").getAttribute("d")?.match(/M/g)).toHaveLength(3);
    expect(container.textContent).toContain("폐업·등록취소·전출(끝 선)");
    expect(screen.getByRole("img").getAttribute("aria-label")).toBe(
      "기록 4건의 영업 기간 그림이에요. 영업 중 1건, 폐업 1건, 등록취소 1건, 전출 1건, 폐업 처리 몰린 날 0일.",
    );
  }); // prettier-ignore

  it("끝 날짜가 없는 등록취소는 그리지 않고 '날짜를 알 수 없는 기록'에 센다", () => {
    const { container } = render(
      <FloorChronicle history={[restaurant(), cancelled(null)]} dataAsOf={AS_OF} />,
    );
    expect(container.textContent).toContain("날짜를 알 수 없는 기록 1건은 그림에 없어요.");
    expect(container.textContent).toContain("폐업(끝 선)");
    expect(container.textContent).not.toContain("등록취소");
    const chart = buildChronicle([restaurant(), cancelled(null)], AS_OF)!;
    expect(chart.others).toEqual([]);
    expect(chart.undated).toBe(1);
  });

  it("등록취소·전출이 없으면 범례·요약 문장은 지금 그대로", () => {
    const { container } = render(<FloorChronicle history={[restaurant(), salon()]} dataAsOf={AS_OF} />);
    expect(container.textContent).toContain("폐업(끝 선)");
    expect(screen.getByRole("img").getAttribute("aria-label")).toBe(
      "기록 2건의 영업 기간 그림이에요. 영업 중 1건, 폐업 1건, 폐업 처리 몰린 날 0일.",
    );
  }); // prettier-ignore
});

describe("이 층 기록의 업종 (docs/40 §4.4-2)", () => {
  it("그룹마다 모양·그룹 이름과 업종 화면 이름·기록 수, 등록표 순서", () => {
    const history = [salon(), restaurant(), cancelled(), transferred(), restaurant()];
    render(<FloorKinds history={history} licenseKinds={kindsOf(history)} />);
    const list = screen.getByRole("list", { name: FLOOR_KINDS_TITLE });
    const rows = within(list)
      .getAllByRole("listitem")
      .map((li) => li.textContent);
    expect(rows).toEqual([
      "음식점·제과점 일반음식점 2건",
      "미용·이용 미용업 1건",
      "노래방·PC방 PC방 2건",
    ]);
    expect(list.querySelectorAll("svg[data-shape]")).toHaveLength(3);
  });

  it("식품만 있는 층에도 쓴다(어떤 업종 기록이 보이는지), 등록표에 없는 종류는 코드 대신 건수만", () => {
    const history = [restaurant(), rec({ license_type: "virtual_unlisted" })];
    render(<FloorKinds history={history} licenseKinds={kindsOf(history)} />);
    const text = screen.getByRole("list", { name: FLOOR_KINDS_TITLE }).textContent ?? "";
    expect(text).toContain("음식점·제과점 일반음식점 1건");
    expect(text).toContain("업종 이름을 알 수 없는 기록 1건");
    expect(text).not.toContain("virtual_unlisted");
  });

  it("기록이 없으면 그리지 않는다", () => {
    const { container } = render(<FloorKinds history={[]} licenseKinds={[]} />);
    expect(container.textContent).toBe("");
  });

  it("countKinds·groupCount는 응답 목록만 본다", () => {
    const history = [restaurant(), salon(), salon()];
    expect(countKinds(history, kindsOf(history))).toEqual({
      groups: [
        { group: kindsFor(["general_restaurant"])[0]!.group, kinds: [{ label: "일반음식점", count: 1 }] },
        { group: kindsFor(["beauty"])[0]!.group, kinds: [{ label: "미용업", count: 2 }] },
      ],
      unknown: 0,
    });
    expect(groupCount(history, kindsOf(history))).toBe(2);
    expect(groupCount(history, undefined)).toBe(0); // 예전 응답(업종 목록 없음)
  }); // prettier-ignore
});

describe("업태별 줄 — 등록취소·전출은 폐업으로 세지 않는다 (docs/40 §4.4)", () => {
  it("'폐업'은 status closed만, 등록취소·전출은 이름별로 휴업 다음에", () => {
    const records = [
      rec({ biz_category: "가상업태", status: "open", closed_on: null }),
      rec({ biz_category: "가상업태" }),
      rec({ biz_category: "가상업태", status: "other", status_label: "등록취소" }),
      rec({ biz_category: "가상업태", status: "other", status_label: "등록취소" }),
      rec({ biz_category: "가상업태", status: "other", status_label: "전출" }),
      rec({ biz_category: "가상업태", status: "other", status_label: null }),
    ];
    const { container } = render(<FloorBizCounts records={records} />);
    expect(container.querySelector("li")!.textContent).toBe(
      "이 층의 가상업태 기록 6건: 영업 중 1, 폐업 1, 등록취소 2, 전출 1, 그 밖의 상태 1",
    );
  });
});

// 가상 예시 기준율 (docs/30 §2 형식)
const SHOWN: BaseRate = {
  display: true,
  hidden_reason: null,
  floor_scale: "single",
  prior_closures_now: 1,
  bucket: "1",
  primary: { scope_code: "11215", scope_label: "가상구", rate: "0.3100", ci: ["0.2900", "0.3300"], n: 800 },
  baseline: { scope_code: "11215", bucket: "0", rate: "0.2950", ci: ["0.2810", "0.3090"], n: 900 },
  secondary: null,
  snapshot_label: "2026-11",
  method_version: "2026.10.1",
}; // prettier-ignore

describe("기준율 카드 — 기준 업종 (docs/40 §4.4-3, 2026-12-08 사용자 결정)", () => {
  it("기준율 그룹 기록이 없는 층(새 업종만)은 카드 대신 정해진 문구만", () => {
    const history = [salon(), cancelled(), transferred()];
    const basis = baseRateBasis(history, BASE_RATE_KINDS);
    expect(basis).toEqual({ kind: "none" });
    const { container } = render(<BaseRateCard baseRate={SHOWN} basis={basis} />);
    expect(container.textContent).toBe(
      "이 층에는 음식점 기록이 없어 폐업률 기준을 보여 주지 않아요.",
    );
    expect(BASE_RATE_TEXT.noBaseRateRecords).toBe(container.textContent);
    expect(screen.queryByRole("region", { name: "비슷한 자리의 3년 내 폐업률" })).toBeNull();
    expect(container.textContent).not.toMatch(/\d+\.\d%/);
    // 카드가 아직 계산 전(null)이어도 같다
    cleanup();
    const again = render(<BaseRateCard baseRate={null} basis={basis} />);
    expect(again.container.textContent).toBe(BASE_RATE_TEXT.noBaseRateRecords);
  });

  it.each([
    ["표시", SHOWN],
    ["표본 부족", { ...SHOWN, display: false, hidden_reason: "insufficient_sample", primary: null, baseline: null }],
    ["검증 미통과", { ...SHOWN, display: false, hidden_reason: "not_confirmed_for_floor_scale", primary: null, baseline: null }],
    ["계산 전", null],
  ] as const)("카드가 보이는 층(%s)에는 늘 '음식점·제과점 기록 기준'", (_, baseRate) => {
    const basis = baseRateBasis([restaurant(), salon()], BASE_RATE_KINDS);
    expect(basis).toEqual({ kind: "present", text: "음식점·제과점 기록 기준" });
    render(<BaseRateCard baseRate={baseRate as BaseRate | null} basis={basis} />);
    const card = screen.getByRole("region", { name: "비슷한 자리의 3년 내 폐업률" });
    expect(within(card).getByTestId("base-rate-basis").textContent).toBe("음식점·제과점 기록 기준");
  }); // prettier-ignore

  it("기준 문구의 그룹 이름은 응답 base_rate_kinds에서 — 웹이 정하지 않는다", () => {
    const renamed = BASE_RATE_KINDS.map((kind) => ({
      ...kind,
      group: { ...kind.group, name: "가상 예시 묶음" },
    }));
    expect(baseRateBasis([restaurant()], renamed)).toEqual({
      kind: "present",
      text: "가상 예시 묶음 기록 기준",
    });
  });

  it("base_rate_kinds가 없는 예전 응답(캐시 1일)이면 카드를 지금처럼, 기준 문구 없이", () => {
    expect(baseRateBasis([salon()], undefined)).toEqual({ kind: "unknown" });
    render(<BaseRateCard baseRate={SHOWN} basis={{ kind: "unknown" }} />);
    expect(screen.getByRole("region", { name: "비슷한 자리의 3년 내 폐업률" })).toBeTruthy();
    expect(screen.queryByTestId("base-rate-basis")).toBeNull();
  });
});

describe("건물 단면 — 새 업종의 영업 중 업종 이름 (docs/40 §13.2)", () => {
  it("영업 중 업종 이름은 응답 label 그대로(미용업·PC방)", () => {
    const kinds = kindsFor(["general_restaurant", "beauty", "pc_room"]);
    render(
      <BuildingSection
        pnu="1121510700100470001"
        licenseKinds={kinds}
        floors={[
          {
            floor: "2",
            record_count: 4,
            open_now_count: 2,
            open_now_license_types: ["beauty", "pc_room"],
            last_closed_on: "2020-03-31",
          },
          {
            floor: "1",
            record_count: 3,
            open_now_count: 2,
            open_now_license_types: ["general_restaurant", "beauty"],
            last_closed_on: null,
          },
        ]}
      />,
    );
    expect(screen.getByRole("link", { name: /^2층 지금 영업 중 2곳 미용업, PC방 기록 4건/ })).toBeTruthy();
    expect(screen.getByRole("link", { name: /^1층 지금 영업 중 2곳 일반음식점, 미용업 기록 3건/ })).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/beauty|pc_room/);
  }); // prettier-ignore
});

describe("그룹 모양 (GroupMark)", () => {
  it("등록표의 모든 그룹 모양을 그리고, 모르는 모양 이름이면 그리지 않는다", () => {
    const shapes = [...new Set(registryKinds().map((kind) => kind.group.shape))];
    expect(shapes.length).toBeGreaterThanOrEqual(3);
    for (const shape of [...shapes, "star" as const]) {
      const { container } = render(<GroupMark shape={shape} />);
      expect(container.querySelector(`svg[data-shape="${shape}"]`)!.children.length).toBe(1);
      cleanup();
    }
    const { container } = render(<GroupMark shape={undefined} />);
    expect(container.innerHTML).toBe("");
  });

  it("방법론 출처의 업종 목록: 원천 이름, 화면 이름이 원천 이름 안에 없으면 괄호로", () => {
    expect(kindSourceNamesText(kindsFor(["bakery", "beauty", "pc_room"]))).toBe(
      "제과점영업·미용업·인터넷컴퓨터게임시설제공업(PC방)",
    );
  });
});
