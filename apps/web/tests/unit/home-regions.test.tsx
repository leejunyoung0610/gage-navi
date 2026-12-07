// @vitest-environment jsdom
/**
 * 환경별 홈 (docs/40 §3·§4.1, T-121 수용 기준). 응답 값은 모두 가상 예시다 — 실제 측정값과 일부러 다르게 넣어
 * 화면 숫자가 응답에서 나오는지 본다. 구 코드·이름도 가상 예시다(판정에 쓰지 않는다는 것을 보려고).
 */
import { cleanup, render, screen, within } from "@testing-library/react";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { FloorScaleRates, NOT_CONFIRMED } from "@/components/home/FloorScaleRates";
import { AreaDetail } from "@/components/home/AreaDetail";
import { HomeKeyNumbers } from "@/components/home/HomeKeyNumbers";
import { MapLegend } from "@/components/home/MapLegend";
import { RegionMap } from "@/components/home/RegionMap";
import { RegionTable } from "@/components/home/RegionTable";
import type { FloorScaleOut, HomeCard } from "@/lib/home";
import {
  DEFAULT_STATE,
  MAX_PINS,
  homeHref,
  parseHomeState,
  parsePins,
  pinHref,
  unpinHref,
} from "@/lib/home-state";
import {
  TEXT,
  needsRoundingNote,
  placeTiles,
  shortName,
  type ClosureRate,
  type RegionItem,
  type RegionsData,
} from "@/lib/regions";

const nav = vi.hoisted(() => ({ pathname: "/" }));
vi.mock("next/navigation", () => ({
  usePathname: () => nav.pathname,
  useRouter: () => ({ push: vi.fn() }),
}));
const home = vi.hoisted(() => ({
  fetchHomeCard: vi.fn<() => Promise<HomeCard>>(),
  fetchRegions: vi.fn<() => Promise<RegionsData | null>>(),
}));
vi.mock("@/lib/home", async (original) => ({ ...(await original()), ...home }));
vi.mock("next/server", () => ({ connection: async () => undefined }));
// 업종 응답은 home-biz.test.tsx에서 본다. 여기서는 응답 없음(외부 호출 없이)
vi.mock("@/lib/biz", async (original) => ({
  ...(await original()),
  fetchBizCategories: async () => null,
}));
// 주소 검색은 따로 테스트한다(AddressSearch.test.tsx). 여기서는 자리만
vi.mock("@/components/HomeAddressSearch", () => ({ HomeAddressSearch: () => null }));

afterEach(cleanup);

// ---- 가상 예시 응답 ----
const ok = (
  rate: string,
  ci: [string, string],
  band: ClosureRate["band"] = null,
  n = 9000,
): ClosureRate => ({ status: "ok", n, rate, ci, band });

const counts = (records: number, bulk = 0) => ({
  records,
  open_now: Math.floor(records / 7),
  opened_in_month: 41,
  closed_in_month: 37,
  closed_bulk_excluded: bulk,
});

/** 서울 가상 값 41.23% — 표시 41.2% */
const SEOUL: RegionItem = {
  code: "11",
  name: "서울특별시",
  closure_rate: ok("0.4123", ["0.4101", "0.4145"]),
  counts: counts(777001, 3),
};

const REGIONS: RegionItem[] = [
  // 낮음 — 상한 0.4119는 표시 41.2%로 서울과 같게 보인다 → 각주
  {
    code: "11110",
    name: "가상일구",
    closure_rate: ok("0.4051", ["0.3983", "0.4119"], "lower"),
    counts: counts(30001),
  },
  // 낮음 — 상한 0.4050(40.5%)은 서울과 다르게 보인다 → 각주 없음
  {
    code: "11140",
    name: "가상이구",
    closure_rate: ok("0.3911", ["0.3772", "0.4050"], "lower"),
    counts: counts(20002),
  },
  {
    code: "11170",
    name: "가상삼구",
    closure_rate: ok("0.4130", ["0.4011", "0.4249"], "similar"),
    counts: counts(10003),
  },
  // 높음 — 하한 0.4124는 표시 41.2% → 각주
  {
    code: "11200",
    name: "가상사구",
    closure_rate: ok("0.4301", ["0.4124", "0.4478"], "higher"),
    counts: counts(5004),
  },
  {
    code: "11215",
    name: "가상오구",
    closure_rate: { status: "insufficient_sample", n: 150, rate: null, ci: null, band: null },
    counts: counts(400),
  },
  // 등록표 배치에 없는 코드(가상 예시) — 맨 아래 줄에 더한다
  { code: "11999", name: "가상구", closure_rate: null, counts: null },
];

const DATA: RegionsData = {
  level: "sigungu",
  parent: "11",
  method_version: "2099.1.1",
  evidence_key: "docs/10 §7.5",
  closure_rate_basis: {
    snapshot_label: "2031-01",
    as_of: "2031-02-03",
    cohort_from: "2005-01-01",
    cohort_to: "2028-02-04",
    excluded_floor_scales: ["large"],
    min_n: 200,
  },
  count_basis: { data_as_of: "2031-02-03", month: "2031-01" },
  seoul: SEOUL,
  regions: REGIONS,
};

const buckets = (base: number) =>
  (["0", "1", "2", "3", "4+"] as const).map((bucket, i) => ({
    bucket,
    n: bucket === "3" ? 150 : 5000 + i,
    events: 1000,
    rate: `0.${base + i}12`,
    ci: [`0.${base + i - 1}55`, `0.${base + i}68`] as [string, string],
  }));
const scale = (holds: boolean, base: number) => ({
  n: 50000,
  event_rate: "0.3000",
  buckets: buckets(base),
  logit: null,
  criterion_a: true,
  criterion_b: holds,
  holds,
});
/** 가상 예시: 대형이 아니라 "소형 복수"가 깨진 경우 — 규모 이름이 아니라 holds로 고르는지 본다 */
const BY_SCALE: FloorScaleOut = {
  single: scale(true, 21),
  small: scale(false, 31),
  large: scale(true, 51),
};

const CARD: HomeCard = {
  coverage: {
    record_count: 777001,
    parcel_count: 12345,
    data_as_of: "2031-02-03",
    record_breakdown: {
      total: 777100,
      without_pnu: 50,
      no_fixed_place: 50,
      without_pnu_and_no_fixed_place: 1,
      suppressed: 0,
    },
    license_kinds: [],
  },
  byFloorScale: BY_SCALE,
  data: { snapshot_label: "2031-01", as_of: "2031-02-03" },
};

const BANNED = [
  "망한 자리",
  "위험한 자리",
  "저주",
  "흉지",
  "대박",
  "승인 보장",
  "대출 확정",
  "100%",
  "무조건",
  "누구나",
];

describe("URL 상태 (docs/40 §4.1)", () => {
  const codes = ["11110", "11140"];
  it("올바른 값은 그대로 읽어요", () => {
    expect(parseHomeState({ gu: "11140", tab: "area", view: "table" }, codes)).toEqual({
      gu: "11140",
      tab: "area",
      view: "table",
      pins: [],
      biz: null,
    });
  });
  it("잘못된 값은 서울 전체·기본값이에요", () => {
    expect(parseHomeState({ gu: "99999", tab: "x", view: ["map", "table"] }, codes)).toEqual(
      DEFAULT_STATE,
    );
    expect(parseHomeState({ gu: "11110" }, [])).toEqual(DEFAULT_STATE);
  });
  it("기본값은 URL에 쓰지 않아요", () => {
    expect(homeHref(DEFAULT_STATE)).toBe("/");
    expect(homeHref(DEFAULT_STATE, { gu: "11110", view: "table" })).toBe("/?gu=11110&view=table");
    expect(
      homeHref({ gu: "11110", tab: "area", view: "map", pins: [], biz: null }, { gu: null }),
    ).toBe("/?tab=area");
  });
});

describe("비교 pin (docs/40 §4.1 T-125)", () => {
  const codes = ["11110", "11140", "11170", "11200"];
  it("담은 순서 그대로 읽어요 — 정렬하지 않아요", () => {
    expect(parsePins(["11170", "11110"], codes)).toEqual(["11170", "11110"]);
    expect(parsePins("11140", codes)).toEqual(["11140"]);
  });
  it("잘못된 값·중복은 무시하고 앞에서부터 3곳까지만", () => {
    expect(parsePins(["99999", "11170", "abc", "11170", "11110"], codes)).toEqual([
      "11170",
      "11110",
    ]);
    expect(parsePins(["11200", "11110", "11170", "11140"], codes)).toEqual([
      "11200",
      "11110",
      "11170",
    ]);
    expect(parsePins(["11110"], [])).toEqual([]);
  });
  it("다른 링크도 pin을 이어 가고, 담기·빼기 링크는 순서를 지켜요", () => {
    const state = { ...DEFAULT_STATE, gu: "11140", pins: ["11170", "11110"] };
    expect(homeHref(state, { view: "table" })).toBe("/?gu=11140&view=table&pin=11170&pin=11110");
    expect(pinHref(state, "11140")).toBe("/?gu=11140&pin=11170&pin=11110&pin=11140");
    expect(pinHref(state, "11170")).toBeNull();
    expect(unpinHref(state, "11170")).toBe("/?gu=11140&pin=11110");
  });
  it("3곳이 차면 담기 링크가 없어요", () => {
    const full = { ...DEFAULT_STATE, pins: ["11110", "11140", "11170"] };
    expect(full.pins).toHaveLength(MAX_PINS);
    expect(pinHref(full, "11200")).toBeNull();
  });
});

describe("반올림 각주 — 표시값 비교 (docs/40 §4.1, 2026-12-03)", () => {
  const seoul = SEOUL.closure_rate;
  it.each([
    ["낮음, 상한이 서울과 같게 보임", REGIONS[0], true],
    ["낮음, 상한이 다르게 보임", REGIONS[1], false],
    ["비슷함", REGIONS[2], false],
    ["높음, 하한이 서울과 같게 보임", REGIONS[3], true],
    ["표본이 적어요", REGIONS[4], false],
    ["값 없음", REGIONS[5], false],
  ])("%s", (_, item, expected) => {
    expect(needsRoundingNote(item!.closure_rate, seoul)).toBe(expected);
  });
  it("서울 값이 없으면 붙이지 않아요", () => {
    expect(needsRoundingNote(REGIONS[0]!.closure_rate, null)).toBe(false);
  });
});

describe("격자 칸 지도 (docs/40 §4.1)", () => {
  it("짧은 이름은 끝의 '구'를 떼요(두 글자는 그대로)", () => {
    expect(shortName("가상일구")).toBe("가상일");
    expect(shortName("중구")).toBe("중구");
  });

  it("등록표에 없는 구는 맨 아래 줄 다음에 놓고, 응답 순서를 바꾸지 않아요", () => {
    const tiles = placeTiles(REGIONS);
    expect(tiles.map((t) => t.item.code)).toEqual(REGIONS.map((r) => r.code));
    expect(tiles.at(-1)).toMatchObject({ column: 0, row: 6 });
  });

  it("칸 aria-label에 구간 이름과 비율, 색은 band에 따라 map-1/2/3, 표본이 적어요는 색 없음", () => {
    render(<RegionMap regions={REGIONS} state={{ ...DEFAULT_STATE, gu: "11140" }} />);
    const link = (name: RegExp) => screen.getByRole("link", { name });
    expect(link(/^가상일구, 3년 내 폐업률 40\.5%, 서울보다 낮음$/).className).toContain("bg-map-1");
    expect(link(/^가상삼구, 3년 내 폐업률 41\.3%, 서울과 비슷함$/).className).toContain("bg-map-2");
    expect(link(/^가상사구, 3년 내 폐업률 43\.0%, 서울보다 높음$/).className).toContain("bg-map-3");
    const few = link(/^가상오구, 3년 내 폐업률 표본이 적어요$/);
    expect(few.className).not.toMatch(/bg-map-/);
    expect(few.textContent).toContain("표본이 적어요");
    expect(link(/^가상구, 3년 내 폐업률 아직 계산하지 않았어요$/).className).not.toMatch(/bg-map-/);
    // 고른 구 표시, 링크는 URL 상태
    expect(link(/^가상이구/).getAttribute("aria-current")).toBe("true");
    expect(link(/^가상이구/).getAttribute("href")).toBe("/?gu=11140");
    // 칸 글자에도 구간 이름
    expect(link(/^가상일구/).textContent).toBe("가상일40.5%낮음");
  });

  it("범례 문구와 한계 한 줄 (docs/10 §7.5 사전 등록 문구)", () => {
    const { container } = render(<MapLegend />);
    const text = container.textContent ?? "";
    for (const label of ["서울보다 낮음", "서울과 비슷함", "서울보다 높음", "표본이 적어요"]) {
      expect(text).toContain(label);
    }
    expect(text).toContain("신뢰구간 기준, 표본이 커서 작은 차이도 구별될 수 있어요");
    expect(text).toContain(
      "업종이나 층 구성 차이를 맞추지 않은 단순 비율이라, 구 자체의 영향으로 볼 수는 없어요.",
    );
  });
});

describe("표로 보기 (docs/40 §4.1)", () => {
  it("응답 순서 그대로, 비율·신뢰구간·구간 이름·각주를 글자로", () => {
    render(<RegionTable data={DATA} state={DEFAULT_STATE} />);
    const rows = screen.getAllByRole("row").slice(1);
    expect(rows.map((row) => within(row).getAllByRole("rowheader")[0]!.textContent)).toEqual([
      "서울 전체",
      ...REGIONS.map((r) => r.name),
    ]);
    expect(rows[0]!.textContent).toContain("41.2% (95% 신뢰구간 41.0~41.5%)");
    expect(rows[0]!.textContent).not.toContain(TEXT.roundingNote);
    expect(rows[1]!.textContent).toContain("40.5% (95% 신뢰구간 39.8~41.2%)서울보다 낮음");
    expect(rows[1]!.textContent).toContain(TEXT.roundingNote);
    expect(rows[2]!.textContent).not.toContain(TEXT.roundingNote);
    expect(rows[4]!.textContent).toContain("서울보다 높음");
    expect(rows[4]!.textContent).toContain(TEXT.roundingNote);
    expect(rows[5]!.textContent).toContain("표본이 적어요");
  });
});

describe("핵심 숫자 4개 (docs/40 §4.1)", () => {
  it("T-124 응답 값, 한 달 창은 응답의 달, 기준일 기준이고 '지난달'이 없어요", () => {
    const { container } = render(
      <HomeKeyNumbers area={SEOUL} seoul={null} countBasis={DATA.count_basis} />,
    );
    const text = container.textContent ?? "";
    expect(text).toContain("41.2% (95% 신뢰구간 41.0~41.5%)");
    expect(text).toContain("111,000곳"); // 777001 / 7 (가상)
    expect(text).toContain("2031년 1월 개업·폐업(신고 기준)");
    expect(text).toContain("개업 41곳 · 폐업 37곳");
    expect(text).toContain("폐업 처리 몰린 날 3곳 제외");
    expect(text).toContain("777,001건");
    expect(text).toContain("2031년 2월 3일 데이터 기준");
    expect(text).not.toContain("지난달");
  });

  it("제외한 수가 0이면 제외 문구가 없어요", () => {
    const { container } = render(
      <HomeKeyNumbers area={REGIONS[0]!} seoul={SEOUL} countBasis={DATA.count_basis} />,
    );
    expect(container.textContent).not.toContain("제외");
    expect(container.textContent).toContain("서울보다 낮음");
    expect(container.textContent).toContain(TEXT.roundingNote);
  });

  it("통계 계산이 실패해 폐업률이 앞 달 카드이면 폐업률 기준일을 따로 적어요 (T-114)", () => {
    // 가상 예시: 기록은 2031-03-04 기준(새 달), 카드는 2031-02-03 기준(앞 달)
    const stale = { ...DATA.closure_rate_basis!, snapshot_label: "2031-02", as_of: "2031-02-03" };
    const { container } = render(
      <HomeKeyNumbers
        area={SEOUL}
        seoul={null}
        countBasis={{ data_as_of: "2031-03-04", month: "2031-02" }}
        rateBasis={stale}
      />,
    );
    const text = container.textContent ?? "";
    expect(text).toContain("3년 내 폐업률은 2031년 2월 3일 데이터 기준");
    expect(text).toContain("나머지는 2031년 3월 4일 데이터 기준");
  });

  it("지도 범례·표 캡션에 폐업률 기준일(카드)을 기록 기준일과 따로 적어요 (T-114)", () => {
    // 가상 예시: 통계 계산이 실패한 달 — 카드 2031-02-03, 기록 2031-03-04
    const stale = { ...DATA.closure_rate_basis!, snapshot_label: "2031-02", as_of: "2031-02-03" };
    const data = {
      ...DATA,
      closure_rate_basis: stale,
      count_basis: { data_as_of: "2031-03-04", month: "2031-02" },
    };
    const { container: legend } = render(<MapLegend rateBasis={stale} />);
    expect(legend.textContent).toContain("3년 내 폐업률 · 2031년 2월 3일 데이터");
    cleanup();
    render(<RegionTable data={data} state={DEFAULT_STATE} />);
    const caption = document.querySelector("caption")!.textContent ?? "";
    expect(caption).toContain("3년 내 폐업률 · 2031년 2월 3일 데이터.");
    expect(caption).toContain("지금 영업 중·기록 수 · 2031년 3월 4일 데이터.");
  });

  it("평소(기준일이 같을 때)에도 지도 범례에 폐업률 기준일이 있어요", () => {
    const { container } = render(<MapLegend rateBasis={DATA.closure_rate_basis} />);
    expect(container.textContent).toContain("3년 내 폐업률 · 2031년 2월 3일 데이터");
  });

  it("폐업률 상세는 카드의 기준일을 적어요 (T-114)", () => {
    const stale = { ...DATA.closure_rate_basis!, snapshot_label: "2031-02", as_of: "2031-02-03" };
    const { container } = render(
      <AreaDetail area={SEOUL} seoul={null} basis={stale} headingId="t" />,
    );
    expect(container.textContent).toContain("2031년 2월 3일 데이터 기준이에요.");
  });

  it("기준일이 같으면 한 줄로 적어요", () => {
    const { container } = render(
      <HomeKeyNumbers
        area={SEOUL}
        seoul={null}
        countBasis={DATA.count_basis}
        rateBasis={DATA.closure_rate_basis}
      />,
    );
    expect(container.textContent).toContain("2031년 2월 3일 데이터 기준");
    expect(container.textContent).not.toContain("나머지는");
  });

  it("셈 기준이 없으면 숫자 자리에 '아직 계산하지 않았어요'", () => {
    const { container } = render(
      <HomeKeyNumbers area={{ ...SEOUL, closure_rate: null }} seoul={null} countBasis={null} />,
    );
    expect(container.textContent).not.toMatch(/%|\d[\d,]*\s*(곳|건)|\d{4}년/);
  });
});

describe("기준율 구역 (docs/40 §4.1)", () => {
  it("holds가 거짓인 규모는 숫자 없이 안내 문구, 나머지는 응답 값과 같아요", () => {
    render(<FloorScaleRates byFloorScale={BY_SCALE} data={CARD.data} headingId="t" />);
    const broken = document.querySelector('[data-scale="small"]')!;
    expect(broken.textContent).toContain(NOT_CONFIRMED);
    expect(broken.textContent).not.toMatch(/%/);
    const single = document.querySelector('[data-scale="single"]')!.textContent ?? "";
    expect(single).toContain("과거 폐업 0회 21.1% (95% 신뢰구간 20.6~21.7%)");
    expect(single).toContain("과거 폐업 4회 이상 25.1% (95% 신뢰구간 24.6~25.7%)");
    expect(single).toContain("과거 폐업 3회 표본이 적어요");
    // 대형도 holds가 참이면 보여 준다(규모 이름으로 정하지 않는다)
    expect(document.querySelector('[data-scale="large"]')!.textContent).toContain("51.1%");
  });
});

describe("홈 페이지 (docs/40 §4.1, T-121)", () => {
  beforeEach(() => {
    home.fetchHomeCard.mockReset();
    home.fetchRegions.mockReset();
  });

  async function renderHome(params: Record<string, string> = {}) {
    const { default: HomePage } = await import("@/app/page");
    const element = await HomePage({ searchParams: Promise.resolve(params) });
    return render(element);
  }

  it("서울 전체 4+ 값(model_card.base_rates)을 쓰지 않고 규모별 값을 보여 줘요", async () => {
    home.fetchHomeCard.mockResolvedValue(CARD);
    home.fetchRegions.mockResolvedValue(DATA);
    const { container } = await renderHome();
    const text = container.textContent ?? "";
    expect(text).toContain("과거 폐업 0회 21.1%");
    expect(text).toContain(NOT_CONFIRMED);
    for (const banned of BANNED) expect(text).not.toContain(banned);
  });

  it("모형 카드에서 by_floor_scale만 가져오고 base_rates(서울 전체 4+)는 가져오지 않아요", async () => {
    const actual = await vi.importActual<typeof import("@/lib/home")>("@/lib/home");
    const fetchMock = vi.fn(async () =>
      Response.json({
        data: {
          method_version: "2099.1.1",
          coverage: CARD.coverage,
          search_match: null,
          model_card: {
            data: { snapshot_label: "2031-01", as_of: "2031-02-03" },
            // 가상 예시: 서울 전체 4+ 값
            base_rates: [{ bucket: "4+", n: 1, events: 1, rate: "0.5777", ci: ["0.5", "0.6"] }],
            by_floor_scale: BY_SCALE,
          },
        },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.example.test");
    vi.stubEnv("API_INTERNAL_URL", "http://api.example.test");
    try {
      const card = await actual.fetchHomeCard();
      expect(card.byFloorScale).toEqual(BY_SCALE);
      expect(JSON.stringify(card)).not.toContain("0.5777");
    } finally {
      vi.unstubAllGlobals();
      vi.unstubAllEnvs();
    }
  });

  it("데스크톱 상세 탭은 요약·폐업률·업종, 폐업률 탭의 URL 값은 tab=area", async () => {
    home.fetchHomeCard.mockResolvedValue(CARD);
    home.fetchRegions.mockResolvedValue(DATA);
    await renderHome({ gu: "11200" });
    const tabs = within(screen.getByRole("navigation", { name: "상세 탭" })).getAllByRole("link");
    expect(tabs.map((a) => a.textContent)).toEqual(["요약", "폐업률", "업종"]);
    expect(tabs.map((a) => a.getAttribute("href"))).toEqual([
      "/?gu=11200",
      "/?gu=11200&tab=area",
      "/?gu=11200&tab=biz",
    ]);
  });

  it("구를 고르면 그 구의 값, 잘못된 구는 서울 전체", async () => {
    home.fetchHomeCard.mockResolvedValue(CARD);
    home.fetchRegions.mockResolvedValue(DATA);
    await renderHome({ gu: "11200", tab: "area" });
    expect(screen.getAllByRole("heading", { name: "가상사구" }).length).toBeGreaterThan(0);
    cleanup();
    await renderHome({ gu: "nope" });
    expect(screen.getAllByRole("heading", { name: "서울 전체" }).length).toBeGreaterThan(0);
  });

  it("자리표시 금지: 응답이 없으면 가짜 숫자·예시 값이 화면에 없어요", async () => {
    home.fetchHomeCard.mockResolvedValue({ coverage: null, byFloorScale: null, data: null });
    home.fetchRegions.mockResolvedValue(null);
    const { container } = await renderHome();
    const text = container.textContent ?? "";
    expect(text).toContain("구별 지표를 불러오지 못했어요");
    // 숫자 + 단위(%·곳·건) 꼴이 하나도 없다 ("3년 내"는 정의 문구)
    expect(text).not.toMatch(/\d[\d,.]*\s*(%|곳|건)/);
    expect(text).not.toMatch(/\d{4}년/);
  });
});

describe("하단 탭 (docs/40 §3)", () => {
  it("3개 탭과 현재 위치", async () => {
    const { MobileTabBar } = await import("@/components/MobileTabBar");
    for (const [pathname, current] of [
      ["/", "지도"],
      ["/place/1121510700100470001/1", "주소 찾기"],
      ["/methodology", "데이터와 방법"],
      ["/privacy", null],
    ] as const) {
      nav.pathname = pathname;
      render(<MobileTabBar />);
      const bar = screen.getByRole("navigation", { name: "하단 탭" });
      const links = within(bar).getAllByRole("link");
      expect(links.map((a) => a.textContent)).toEqual(["지도", "주소 찾기", "데이터와 방법"]);
      expect(links.map((a) => a.getAttribute("href"))).toEqual([
        "/",
        "/#address-search",
        "/methodology",
      ]);
      const active = links.filter((a) => a.getAttribute("aria-current") === "page");
      expect(active.map((a) => a.textContent)).toEqual(current ? [current] : []);
      cleanup();
    }
  });

  it("관리자 화면에는 없어요", async () => {
    const { MobileTabBar } = await import("@/components/MobileTabBar");
    nav.pathname = "/admin/queue";
    const { container } = render(<MobileTabBar />);
    expect(container.innerHTML).toBe("");
  });
});

describe("서버는 User-Agent를 읽지 않아요 (ADR-027·032)", () => {
  function files(dir: string): string[] {
    return readdirSync(dir).flatMap((name) => {
      const path = join(dir, name);
      return statSync(path).isDirectory() ? files(path) : /\.tsx?$/.test(name) ? [path] : [];
    });
  }
  it("app/·components/에서 요청 헤더의 user-agent를 읽는 코드가 없어요", () => {
    const root = join(import.meta.dirname, "../..");
    const middleware = ["middleware.ts", "middleware.js"].filter((name) => {
      try {
        return statSync(join(root, name)).isFile();
      } catch {
        return false;
      }
    });
    expect(middleware).toEqual([]);
    for (const path of [...files(join(root, "app")), ...files(join(root, "components"))]) {
      const source = readFileSync(path, "utf8");
      expect(source, path).not.toMatch(/\.get\(\s*["'`]user-agent["'`]\s*\)/i);
      expect(source, path).not.toMatch(/userAgent\(/);
    }
  });
});
