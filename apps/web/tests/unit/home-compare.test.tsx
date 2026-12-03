// @vitest-environment jsdom
/**
 * 데스크톱 미리보기·비교 (docs/40 §4.1 "T-125에서 정한 것", T-125 수용 기준).
 * 구 코드·이름·값은 모두 가상 예시다.
 */
import { act, cleanup, render, screen, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

import { FINE_POINTER_QUERY, MapEnhance } from "@/components/home/MapEnhance";
import { isEditable, isSearchShortcut, nextTile } from "@/components/home/map-enhance-fine";
import { PIN_TEXT, PinControl, PinList } from "@/components/home/PinCompare";
import { RegionMap } from "@/components/home/RegionMap";
import { DEFAULT_STATE, type HomeState } from "@/lib/home-state";
import { sendMeasureEvent } from "@/lib/measure";
import { previewsOf, type ClosureRate, type RegionItem, type RegionsData } from "@/lib/regions";

// 로더 테스트용: 조각이 붙었는지만 센다(본체는 아래에서 실제 모듈로 테스트)
const fine = vi.hoisted(() => ({ attach: vi.fn() }));
vi.mock("@/components/home/map-enhance-fine", async (original) => ({
  ...(await original<typeof import("@/components/home/map-enhance-fine")>()),
  attachFine: () => {
    fine.attach();
    return () => undefined;
  },
}));

afterEach(() => {
  cleanup();
  fine.attach.mockClear();
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

// ---- 가상 예시 응답 ----
const ok = (rate: string, ci: [string, string], band: ClosureRate["band"]): ClosureRate => ({
  status: "ok",
  n: 9000,
  rate,
  ci,
  band,
});
const counts = {
  records: 7001,
  open_now: 1001,
  opened_in_month: 1,
  closed_in_month: 2,
  closed_bulk_excluded: 0,
};
const SEOUL: RegionItem = {
  code: "11",
  name: "서울특별시",
  closure_rate: ok("0.4123", ["0.4101", "0.4145"], null),
  counts,
};
const REGIONS: RegionItem[] = [
  {
    code: "11110",
    name: "가상일구",
    closure_rate: ok("0.3051", ["0.2983", "0.3119"], "lower"),
    counts,
  },
  {
    code: "11140",
    name: "가상이구",
    closure_rate: ok("0.5911", ["0.5772", "0.6050"], "higher"),
    counts,
  },
  {
    code: "11170",
    name: "가상삼구",
    closure_rate: ok("0.4130", ["0.4011", "0.4249"], "similar"),
    counts,
  },
  {
    code: "11200",
    name: "가상사구",
    closure_rate: { status: "insufficient_sample", n: 150, rate: null, ci: null, band: null },
    counts: null,
  },
];
const DATA: RegionsData = {
  level: "sigungu",
  parent: "11",
  method_version: "2099.1.1",
  evidence_key: "docs/10 §7.5",
  closure_rate_basis: null,
  count_basis: null,
  seoul: SEOUL,
  regions: REGIONS,
};
const state = (patch: Partial<HomeState>): HomeState => ({ ...DEFAULT_STATE, ...patch });

describe("비교 담기·빼기 링크 (JS 없이)", () => {
  it("서울 전체에서는 담기 링크가 없어요", () => {
    const { container } = render(<PinControl state={state({})} name="서울 전체" />);
    expect(container.textContent).toBe("");
  });
  it("고른 구를 담는 링크는 담은 순서 끝에 더해요", () => {
    render(<PinControl state={state({ gu: "11140", pins: ["11170"] })} name="가상이구" />);
    expect(
      screen.getByRole("link", { name: `가상이구 ${PIN_TEXT.add}` }).getAttribute("href"),
    ).toBe("/?gu=11140&pin=11170&pin=11140");
  });
  it("이미 담은 구는 빼기 링크", () => {
    render(<PinControl state={state({ gu: "11170", pins: ["11110", "11170"] })} name="가상삼구" />);
    expect(
      screen.getByRole("link", { name: `가상삼구 ${PIN_TEXT.remove}` }).getAttribute("href"),
    ).toBe("/?gu=11170&pin=11110");
  });
  it("4곳째는 담기지 않고 이유를 화면에 보여 줘요(alert 아님)", () => {
    const alert = vi.fn();
    vi.stubGlobal("alert", alert);
    render(
      <PinControl
        state={state({ gu: "11200", pins: ["11110", "11140", "11170"] })}
        name="가상사구"
      />,
    );
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByRole("status").textContent).toBe(PIN_TEXT.full);
    expect(PIN_TEXT.full).toContain("비교는 3곳까지");
    expect(alert).not.toHaveBeenCalled();
  });
});

describe("나란히 보기", () => {
  it("담은 순서 그대로 보여요 — 정렬·순위 없음", () => {
    render(
      <PinList state={state({ pins: ["11170", "11110", "11140"] })} data={DATA} headingId="p" />,
    );
    const items = within(screen.getByRole("list")).getAllByRole("listitem");
    expect(items.map((li) => li.querySelector("p")?.textContent)).toEqual([
      "가상삼구",
      "가상일구",
      "가상이구",
    ]);
    // 값·구간은 응답 값(서울 기준 구간)
    expect(items[1]!.textContent).toContain("30.5%");
    expect(items[1]!.textContent).toContain("서울보다 낮음");
    expect(screen.getByText(PIN_TEXT.note)).toBeTruthy();
    expect(PIN_TEXT.note).toBe("담은 순서대로 보여요. 신뢰구간이 겹치면 차이가 없을 수도 있어요.");
  });
  it("구끼리 높다·낮다를 판정하는 문구가 없어요", () => {
    const { container } = render(
      <PinList state={state({ pins: ["11140", "11110"] })} data={DATA} headingId="p" />,
    );
    const text = container.textContent ?? "";
    expect(text).not.toMatch(/가상\S*구보다/);
    expect(text).not.toMatch(/가장|순위|\d위|더 높|더 낮/);
  });
  it("담은 구가 없으면 그리지 않아요", () => {
    const { container } = render(<PinList state={state({})} data={DATA} headingId="p" />);
    expect(container.textContent).toBe("");
  });
});

function stubMatchMedia(matches: (query: string) => boolean) {
  vi.stubGlobal(
    "matchMedia",
    vi.fn((query: string) => ({ matches: matches(query), media: query })),
  );
}

describe("조각은 정밀 포인터에서만 붙어요", () => {
  it("터치 기기(pointer: coarse)에서는 조각을 불러오지 않아요", async () => {
    stubMatchMedia((q) => q.includes("coarse"));
    render(<MapEnhance previews={[]} />);
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
    expect(window.matchMedia).toHaveBeenCalledWith(FINE_POINTER_QUERY);
    expect(fine.attach).not.toHaveBeenCalled();
  });
  it("(hover: hover) and (pointer: fine)에서는 붙어요", async () => {
    stubMatchMedia((q) => q === FINE_POINTER_QUERY);
    render(<MapEnhance previews={[]} />);
    await vi.waitFor(() => expect(fine.attach).toHaveBeenCalledTimes(1));
  });
  it("로더는 아무것도 그리지 않아요(같은 URL은 같은 HTML)", () => {
    stubMatchMedia(() => false);
    const { container } = render(<MapEnhance previews={[]} />);
    expect(container.innerHTML).toBe("");
  });
});

// ---- 조각 본체 (실제 모듈) ----
async function realAttach() {
  const real = await vi.importActual<typeof import("@/components/home/map-enhance-fine")>(
    "@/components/home/map-enhance-fine",
  );
  return real.attachFine;
}

function mountHome(selected: string | null = null) {
  const search = document.createElement("div");
  search.id = "address-search";
  search.innerHTML = `<input type="search" /><span data-shortcut-hint class="hidden"></span><textarea></textarea>`;
  document.body.append(search);
  const host = document.createElement("div");
  document.body.append(host);
  render(<RegionMap regions={REGIONS} state={state({ gu: selected })} />, { container: host });
}

function key(target: EventTarget, init: KeyboardEventInit) {
  const event = new KeyboardEvent("keydown", { bubbles: true, cancelable: true, ...init });
  target.dispatchEvent(event);
  return event;
}

describe("조각 본체 — 화살표 이동·미리보기·단축키", () => {
  it("지도는 로빙 tabindex — 고른 칸만 Tab으로 들어가고, 화살표로 칸 자리를 따라 움직여요", async () => {
    mountHome("11140");
    const detach = (await realAttach())(document, previewsOf(REGIONS));
    const tile = (name: string) => screen.getByRole("link", { name: new RegExp(`^${name}`) });
    // 등록표 자리(가상 예시 코드는 실제 칸 자리를 빌린다): 11110 [3,1] 11140 [2,2] 11170 [2,3] 11200 [3,3]
    expect(tile("가상이구").tabIndex).toBe(0);
    expect(tile("가상일구").tabIndex).toBe(-1);
    tile("가상이구").focus();
    key(tile("가상이구"), { key: "ArrowDown" });
    expect(document.activeElement).toBe(tile("가상삼구"));
    key(tile("가상삼구"), { key: "ArrowRight" });
    expect(document.activeElement).toBe(tile("가상사구"));
    expect(tile("가상사구").tabIndex).toBe(0);
    expect(tile("가상이구").tabIndex).toBe(-1);
    key(tile("가상사구"), { key: "Home" });
    expect(document.activeElement).toBe(tile("가상일구"));
    detach();
    expect(tile("가상일구").hasAttribute("tabindex")).toBe(false);
  });

  it("포커스한 칸의 값을 미리보기로 보여 줘요(응답 값)", async () => {
    mountHome();
    const detach = (await realAttach())(document, previewsOf(REGIONS));
    const link = screen.getByRole("link", { name: /^가상일구/ });
    act(() => link.focus());
    const tip = screen.getByRole("tooltip");
    expect(tip.hidden).toBe(false);
    expect(tip.textContent).toContain("3년 내 폐업률 30.5% (95% 신뢰구간 29.8~31.2%)");
    expect(tip.textContent).toContain("서울보다 낮음");
    expect(tip.textContent).toContain("지금 영업 중 1,001곳");
    expect(link.getAttribute("aria-describedby")).toBe(tip.id);
    key(link, { key: "Escape" });
    expect(tip.hidden).toBe(true);
    detach();
  });

  it("Ctrl+K로 검색창에 가고, 안내 글자와 aria-keyshortcuts도 같은 키예요", async () => {
    mountHome();
    vi.spyOn(navigator, "platform", "get").mockReturnValue("Win32");
    const detach = (await realAttach())(document, []);
    const input = document.querySelector<HTMLInputElement>('input[type="search"]')!;
    expect(input.getAttribute("aria-keyshortcuts")).toBe("Control+K");
    expect(document.querySelector("[data-shortcut-hint]")!.textContent).toBe("Ctrl+K로 바로 찾기");
    const event = key(document.body, { key: "k", ctrlKey: true });
    expect(event.defaultPrevented).toBe(true);
    expect(document.activeElement).toBe(input);
    detach();
  });

  it("입력창·텍스트 영역에 포커스가 있으면 동작하지 않고, 한 글자 단축키는 없어요", async () => {
    mountHome();
    vi.spyOn(navigator, "platform", "get").mockReturnValue("Win32");
    const detach = (await realAttach())(document, []);
    const input = document.querySelector<HTMLInputElement>('input[type="search"]')!;
    const textarea = document.querySelector("textarea")!;
    textarea.focus();
    const event = key(textarea, { key: "k", ctrlKey: true });
    expect(event.defaultPrevented).toBe(false);
    expect(document.activeElement).toBe(textarea);
    textarea.blur();
    for (const single of ["/", "k", "s"]) {
      expect(key(document.body, { key: single }).defaultPrevented).toBe(false);
    }
    expect(document.activeElement).not.toBe(input);
    detach();
  });

  it("Mac은 ⌘K (Ctrl+K는 아니에요)", () => {
    const k = (init: KeyboardEventInit) => new KeyboardEvent("keydown", { key: "k", ...init });
    expect(isSearchShortcut(k({ metaKey: true }), true)).toBe(true);
    expect(isSearchShortcut(k({ ctrlKey: true }), true)).toBe(false);
    expect(isSearchShortcut(k({ ctrlKey: true }), false)).toBe(true);
    expect(isSearchShortcut(k({ ctrlKey: true, shiftKey: true }), false)).toBe(false);
    expect(isSearchShortcut(new KeyboardEvent("keydown", { key: "/" }), false)).toBe(false);
  });

  it("편집 가능한 자리를 알아봐요", () => {
    document.body.innerHTML = `<input id="a"/><select id="b"></select><div id="c" contenteditable="true"><span id="d"></span></div><a id="e" href="/">x</a>`;
    for (const id of ["a", "b", "d"]) expect(isEditable(document.getElementById(id))).toBe(true);
    expect(isEditable(document.getElementById("e"))).toBe(false);
  });

  it("빈 자리를 건너 가장 가까운 줄·열로 움직여요", () => {
    const t = (col: number, row: number) => ({ el: document.body, code: `${col}${row}`, col, row });
    const tiles = [t(3, 0), t(0, 2), t(1, 2), t(5, 2)];
    // 열 3에서 아래로: 열 1과 5가 같이 2칸 차이 → 왼쪽(열이 작은 쪽)
    expect(nextTile(tiles, tiles[0]!, "ArrowDown")).toBe(tiles[2]);
    expect(nextTile(tiles, tiles[2]!, "ArrowRight")).toBe(tiles[3]);
    expect(nextTile(tiles, tiles[1]!, "ArrowLeft")).toBeNull();
    expect(nextTile(tiles, tiles[0]!, "ArrowUp")).toBeNull();
  });
});

describe("방문 측정에 pin·미리보기 정보가 없어요 (T-104)", () => {
  it("pin이 든 화면에서도 본문은 {event, date}뿐이고 페이지 주소를 보내지 않아요", async () => {
    window.history.replaceState(null, "", "/?gu=11140&pin=11110&pin=11140");
    const fetchMock = vi.fn(async () => new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "https://api.example.test");
    await sendMeasureEvent("first_visit", "2031-01-01");
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).not.toContain("pin");
    expect(JSON.parse(init.body as string)).toEqual({ event: "first_visit", date: "2031-01-01" });
    expect(init.referrerPolicy).toBe("no-referrer");
    window.history.replaceState(null, "", "/");
    vi.unstubAllEnvs();
  });
  it("조각은 측정 모듈을 쓰지 않아요", () => {
    const source = readFileSync(
      join(import.meta.dirname, "../../components/home/map-enhance-fine.ts"),
      "utf8",
    );
    expect(source).not.toMatch(/measure/);
  });
});
