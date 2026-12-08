// @vitest-environment jsdom
/**
 * 건물 단면 (필지 페이지 층 목록, docs/40 §13.2, T-133). 층·건수·날짜는 모두 가상 예시다.
 *
 * - 위층 → 지하층, 지상·지하 구분선, 사이의 기록 없는 층 묶음, 층이 많은 건물의 생략
 * - 한 줄 글자: 층 이름 · 지금 영업 중(업종 이름은 응답 `license_kinds`) · 기록 수 · 최근 폐업 연도
 * - 목록 구조와 링크 이름(화면 읽기 프로그램), 색만으로 전하지 않는다(§1-5), 금지 표현(§6)
 */
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { BuildingSection } from "@/components/BuildingSection";
import {
  buildingSection,
  FILL_MAX_FLOORS,
  floorLine,
  MAX_KIND_LABELS,
  TEXT,
  type FloorItem,
  type SectionRow,
} from "@/lib/building";

import { registryKinds } from "./license-kinds";

afterEach(cleanup);

const PNU = "1121510700100470001"; // 가상 예시
const KINDS = registryKinds();
const [FIRST, SECOND, THIRD] = KINDS;

const item = (floor: string, overrides: Partial<FloorItem> = {}): FloorItem => ({
  floor,
  record_count: 3,
  open_now_count: 0,
  open_now_license_types: [],
  last_closed_on: null,
  ...overrides,
});

/** 줄을 글자 하나로: 기록 있는 층은 층 값, 묶음은 "(이름)" */
const shape = (rows: readonly SectionRow[]) =>
  rows.map((row) => (row.kind === "floor" ? row.floor : `(${row.name})`));

describe("buildingSection — 줄 순서와 묶음", () => {
  it("위층 → 지하층, 옥탑이 맨 위, 응답 순서(아래층 → 위층)와 상관없이", () => {
    const floors = ["B2", "B1", "1", "2", "RF"].map((f) => item(f));
    const { rows, groundIndex, omitted } = buildingSection(floors, KINDS);
    expect(shape(rows)).toEqual(["RF", "2", "1", "B1", "B2"]);
    expect(groundIndex).toBe(3); // 첫 지하 줄 위에 구분선
    expect(omitted).toBe(false);
    expect(shape(buildingSection([...floors].reverse(), KINDS).rows)).toEqual(shape(rows));
  });

  it("사이의 기록 없는 층은 이어진 것끼리 한 줄(링크 아님) — 1층까지, 지하는 지하 1층부터", () => {
    const { rows } = buildingSection([item("B3"), item("3"), item("6")], KINDS);
    expect(shape(rows)).toEqual(["6", "(4~5층)", "3", "(1~2층)", "(지하 1~2층)", "B3"]);
    expect(rows.filter((r) => r.kind === "empty").every((r) => r.key.startsWith("empty-"))).toBe(
      true,
    );
  });

  it("지상만 또는 지하만 있으면 구분선이 없다", () => {
    expect(buildingSection([item("1"), item("2")], KINDS).groundIndex).toBeNull();
    const below = buildingSection([item("B1"), item("B2")], KINDS);
    expect(shape(below.rows)).toEqual(["B1", "B2"]);
    expect(below.groundIndex).toBeNull();
  });

  it(`지상 + 지하가 ${FILL_MAX_FLOORS}층 이하면 채우고, 넘으면 기록 있는 층만 그리고 생략했다고 써요`, () => {
    const fits = buildingSection([item("B2"), item("1"), item("18")], KINDS);
    expect(shape(fits.rows)).toEqual(["18", "(2~17층)", "1", "(지하 1층)", "B2"]);
    expect(fits.omitted).toBe(false);

    const tall = buildingSection(
      [item("B3"), item("B1"), item("1"), item("27"), item("RF")],
      KINDS,
    );
    expect(shape(tall.rows)).toEqual(["RF", "27", "1", "B1", "B3"]);
    expect(tall.omitted).toBe(true);
    expect(tall.groundIndex).toBe(3);
  });

  it("층이 많아도 빠진 층이 없으면 생략 문구가 없다", () => {
    const floors = Array.from({ length: 21 }, (_, i) => item(String(i + 1)));
    const result = buildingSection(floors, KINDS);
    expect(result.rows).toHaveLength(21);
    expect(result.omitted).toBe(false);
  });

  it("층 값이 아니면 오류(API 계약 — docs/10 §3)", () => {
    expect(() => buildingSection([item("1F")], KINDS)).toThrow(RangeError);
  });
});

describe("floorLine — 한 줄의 글자", () => {
  it("영업 중: 곳 수와 업종 이름(서버 값, 응답 순서), 기록 수, 최근 폐업 연도", () => {
    const line = floorLine(
      item("1", {
        record_count: 2370,
        open_now_count: 12,
        open_now_license_types: [FIRST!.code, THIRD!.code],
        last_closed_on: "2025-08-30",
      }),
      KINDS,
    );
    expect(line).toEqual({
      name: "1층",
      open: true,
      now: "지금 영업 중 12곳",
      kinds: `${FIRST!.label}, ${THIRD!.label}`,
      records: "기록 2,370건",
      lastClosed: "최근 폐업 2025년",
    });
  });

  it("영업 중 기록이 없으면 '지금 영업 중 기록 없음', 폐업일이 없으면 연도 없음", () => {
    expect(floorLine(item("B1"), KINDS)).toMatchObject({
      name: "지하 1층",
      open: false,
      now: TEXT.noOpen,
      kinds: null,
      lastClosed: null,
    });
  });

  it("이름을 모르는 업종 코드는 보여 주지 않는다(코드 글자도 없음)", () => {
    const line = floorLine(
      item("2", { open_now_count: 2, open_now_license_types: ["virtual_unlisted", SECOND!.code] }),
      KINDS,
    );
    expect(line.kinds).toBe(SECOND!.label);
    const unknown = floorLine(
      item("2", { open_now_count: 1, open_now_license_types: ["virtual_unlisted"] }),
      KINDS,
    );
    expect(unknown.kinds).toBeNull();
    expect(unknown.now).toBe("지금 영업 중 1곳");
  });

  it(`업종 이름은 ${MAX_KIND_LABELS}개까지, 나머지는 "외 {k}개 업종"`, () => {
    // 가상 예시 종류 5개 — 등록표가 넓어진 뒤(T-111)의 모양
    const many = Array.from({ length: 5 }, (_, i) => ({
      ...FIRST!,
      code: `virtual_${i}`,
      label: `가상 업종 ${i}`,
    }));
    const line = floorLine(
      item("1", { open_now_count: 5, open_now_license_types: many.map((k) => k.code) }),
      many,
    );
    expect(line.kinds).toBe("가상 업종 0, 가상 업종 1, 가상 업종 2 외 2개 업종");
  });

  it("새 필드가 없는 예전 응답(캐시 1일)이면 업종 이름·폐업 연도만 비운다", () => {
    const old = { floor: "1", record_count: 4, open_now_count: 1 } as unknown as FloorItem;
    expect(floorLine(old, undefined)).toMatchObject({
      now: "지금 영업 중 1곳",
      kinds: null,
      records: "기록 4건",
      lastClosed: null,
    });
  });
});

describe("BuildingSection — 화면", () => {
  const floors = [
    item("B1", {
      open_now_count: 1,
      open_now_license_types: [SECOND!.code],
      last_closed_on: "2019-08-30",
    }),
    item("1", {
      record_count: 30,
      open_now_count: 8,
      open_now_license_types: [FIRST!.code, SECOND!.code],
      last_closed_on: "2025-08-30",
    }),
    item("3", { record_count: 2, last_closed_on: "2008-08-30" }),
  ];

  it("목록 하나(ol)에 층마다 한 줄, 기록 있는 층은 줄 전체가 그 층 링크", () => {
    render(<BuildingSection pnu={PNU} floors={floors} licenseKinds={KINDS} />);
    const list = screen.getByRole("list", { name: TEXT.listLabel });
    expect(list.tagName).toBe("OL");
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(4); // 3층 · 2층(기록 없음) · 1층 · 지하 1층
    const links = within(list).getAllByRole("link");
    expect(links.map((a) => a.getAttribute("href"))).toEqual([
      `/place/${PNU}/3`,
      `/place/${PNU}/1`,
      `/place/${PNU}/B1`,
    ]);
    // 링크 이름 = 층 이름 · 지금 영업 중 · 업종 · 기록 수 · 최근 폐업 (모두 글자)
    expect(links[1]!.textContent).toMatch(
      new RegExp(
        `^1층 지금 영업 중 8곳 ${FIRST!.label}, ${SECOND!.label} 기록 30건 · 최근 폐업 2025년`,
      ),
    );
    expect(links[0]!.textContent).toMatch(
      /^3층 지금 영업 중 기록 없음 기록 2건 · 최근 폐업 2008년/,
    );
    // 기록 없는 층은 링크가 아니다(층 페이지가 없다)
    const empty = items[1]!;
    expect(empty.textContent).toBe("2층 기록 없음");
    expect(within(empty).queryByRole("link")).toBeNull();
  });

  it("지상·지하 구분선은 그림(화면 읽기 프로그램에는 숨김), 지하 층 이름이 글자로 전한다", () => {
    render(<BuildingSection pnu={PNU} floors={floors} licenseKinds={KINDS} />);
    const ground = screen.getByTestId("ground-line");
    expect(ground.getAttribute("aria-hidden")).toBe("true");
    expect(ground.textContent).toContain(TEXT.above);
    expect(ground.textContent).toContain(TEXT.below);
    // 구분선은 첫 지하 줄 안, 그 줄의 링크보다 앞
    const basement = ground.closest("li")!;
    expect(within(basement).getByRole("link").textContent).toMatch(/^지하 1층/);
  });

  it("영업 중 표시는 모양(채운 네모 / 없음)과 글자를 함께 쓴다 — 색만으로 전하지 않는다", () => {
    const { container } = render(
      <BuildingSection pnu={PNU} floors={floors} licenseKinds={KINDS} />,
    );
    const marks = [...container.querySelectorAll("[data-open]")];
    expect(marks.map((m) => m.getAttribute("data-open"))).toEqual(["false", "true", "true"]);
    for (const mark of marks) {
      expect(mark.getAttribute("aria-hidden")).toBe("true");
      // 모양: 영업 중은 채운 네모(진초록 안내판 위 라임 — 불 켜진 창, T-141), 없으면 빈 자리
      // (체크 상자로 읽히는 테두리 네모를 쓰지 않는다)
      const open = mark.getAttribute("data-open") === "true";
      expect(mark.className.includes("bg-signal")).toBe(open);
      expect(mark.className).not.toMatch(/\bborder/);
      // 같은 줄(링크)에 글자
      expect(mark.closest("a")!.textContent).toMatch(/지금 영업 중/);
    }
  });

  it("기록이 있는 층만 그린 건물은 생략했다고 쓴다", () => {
    render(
      <BuildingSection
        pnu={PNU}
        floors={[item("1"), item("25"), item("B1")]}
        licenseKinds={KINDS}
      />,
    );
    const note = screen.getByText(TEXT.omitted);
    expect(screen.queryByText(TEXT.empty)).toBeNull();
    // 목록을 읽기 전에 알도록 목록보다 앞
    const list = screen.getByRole("list", { name: TEXT.listLabel });
    expect(note.compareDocumentPosition(list) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("층이 없으면 그리지 않는다(층을 알 수 없는 기록만 있는 필지)", () => {
    const { container } = render(<BuildingSection pnu={PNU} floors={[]} licenseKinds={KINDS} />);
    expect(container.textContent).toBe("");
  });

  it("금지 표현·업종끼리 견주는 말·예측 숫자가 없다 (docs/40 §6, ADR-005)", () => {
    const { container } = render(
      <BuildingSection pnu={PNU} floors={floors} licenseKinds={KINDS} />,
    );
    const text = container.textContent ?? "";
    for (const banned of [
      "망한 자리",
      "위험",
      "저주",
      "흉지",
      "대박",
      "100%",
      "무조건",
      "누구나",
      "높",
      "낮",
      "순위",
      "추천",
      "확률",
      "%",
    ]) {
      expect(text).not.toContain(banned);
    }
  });
});
