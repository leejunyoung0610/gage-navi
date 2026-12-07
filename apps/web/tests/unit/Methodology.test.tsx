// @vitest-environment jsdom
/**
 * 방법론 페이지 본문 (docs/40 §4.9, T-034 수용 기준).
 * 응답 값은 모두 가상 예시다 — 실제 측정값과 일부러 다르게 넣어, 화면 숫자가 응답에서 나오는지 본다.
 */
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { Methodology } from "@/components/Methodology";
import type {
  BucketOut,
  ModelCard,
  ModelCardData,
  ScaleResult,
  SearchMatch,
  SettingResult,
} from "@/lib/methodology";

import { kindsFor, registryKinds } from "./license-kinds";

afterEach(cleanup);

const BUCKETS = ["0", "1", "2", "3", "4+"] as const;

function buckets(zero: string, many: string): BucketOut[] {
  return BUCKETS.map((bucket) => ({
    bucket,
    n: 1000,
    events: 300,
    rate: bucket === "0" ? zero : bucket === "4+" ? many : "0.3500",
    ci: bucket === "0" ? ["0.2001", "0.2201"] : ["0.3001", "0.4001"],
  }));
}

function setting(n: number, zero: string, many: string, or: number, ok = true): SettingResult {
  return {
    is_default: false,
    n,
    event_rate: "0.3000",
    buckets: buckets(zero, many),
    logit: { n: n - 10, or_per_prior: or, ci: [or - 0.01, or + 0.01], p: 0.0004 },
    criterion_a: true,
    criterion_b: ok,
  };
}

function scale(n: number, holds: boolean): ScaleResult {
  return { ...setting(n, "0.2100", "0.4400", holds ? 1.21 : 1.01, holds), holds };
}

// 가상 예시
const CARD: ModelCard = {
  data: {
    snapshot_label: "2031-04",
    license_group: "food3",
    as_of: "2031-04-05",
    cohort_from: "2005-01-01",
    cohort_to: "2028-04-06",
    n: 123457,
    event_rate: "0.3333",
  },
  default_setting: {
    bulk_exclusion: "surge_rule",
    convenience_store: "excluded",
    exclude_stale: "none",
    floor_unknown: "all",
  },
  base_rates: buckets("0.2222", "0.5555"),
  logit: {
    n: 120001,
    or_per_prior: 1.2346,
    ci: [1.2001, 1.2701],
    p: 1e-20,
    spec: "가상",
    se: "가상",
    with_other_floor_control: { or_per_prior: 1.3111, ci: [1.3, 1.32], or_other_floor: 0.9871 },
  },
  by_sigungu: [
    { sigungu: "가상구", n: 5001, or: 1.4321, ci: [1.3001, 1.5001] },
    { sigungu: "나상구", n: 4002, or: 0.9123, ci: [0.8001, 1.0501] },
    { sigungu: "다상구", n: 12, or: null, ci: null },
  ],
  out_of_time: { train: "2005-2016", test: "2017-2024", auc_base: 0.5712, auc_with_prior: 0.5788 },
  sensitivity: {
    bulk_exclusion: {
      none: setting(130001, "0.2011", "0.5011", 1.114),
      surge_rule: { ...setting(123457, "0.2222", "0.5555", 1.2345), is_default: true },
      w0_citywide_100: setting(122002, "0.2033", "0.5033", 1.133),
    },
    convenience_store: {
      excluded: setting(123457, "0.2222", "0.5555", 1.2345),
      included: setting(125003, "0.2044", "0.5044", 1.144),
    },
    exclude_stale: {
      none: setting(123457, "0.2222", "0.5555", 1.2345),
      same_ho: setting(121004, "0.2055", "0.5055", 1.155),
      same_ho_or_area: setting(120005, "0.2066", "0.5066", 1.166),
    },
    floor_unknown: {
      all: setting(123457, "0.2222", "0.5555", 1.2345),
      exclude_parcels_with_floorless_closure: setting(60006, "0.2077", "0.5077", 1.177, false),
    },
    bulk_as_censored: {
      n: 130001,
      buckets: [
        { bucket: "0", n: 1, censored: 0, rate: 0.21234, ci: [0.2, 0.22] },
        { bucket: "4+", n: 1, censored: 0, rate: 0.54321, ci: [0.53, 0.55] },
      ],
    },
    license_type: {
      general_restaurant: setting(90001, "0.2088", "0.4088", 1.088),
      rest_restaurant: setting(30002, "0.2099", "0.6099", 1.199),
      bakery: setting(3003, "0.2111", "0.6111", 1.011),
    },
  },
  robustness: { holds: false, failures: [] },
  by_floor_scale: {
    single: scale(80000, true),
    small: scale(30000, true),
    large: scale(20000, false),
  },
  by_floor_scale_full_history: null,
  floor_record_count: null,
  single_with_open_neighbor: null,
  by_attribute: {
    floor_position: [
      { group: "basement", n: 7001, events: 3001, rate: "0.4287", ci: ["0.4171", "0.4403"] },
      { group: "ground", n: 9002, events: 3002, rate: "0.3335", ci: ["0.3238", "0.3433"] },
      { group: "upper", n: 5003, events: 1503, rate: "0.3004", ci: ["0.2878", "0.3133"] },
      { group: "other", n: 17, events: 2, rate: "0.1176", ci: ["0.0329", "0.3434"] },
    ],
    area_band: [
      { group: "unknown", n: 311, events: 201, rate: "0.6463", ci: ["0.5916", "0.6974"] },
      { group: "lt10", n: 6004, events: 2604, rate: "0.4337", ci: ["0.4212", "0.4463"] },
      { group: "10-20", n: 5005, events: 1705, rate: "0.3407", ci: ["0.3276", "0.3539"] },
      { group: "50+", n: 4006, events: 806, rate: "0.2012", ci: ["0.1890", "0.2139"] },
    ],
    open_year: [
      { group: "2005", n: 1007, events: 307, rate: "0.3049", ci: ["0.2771", "0.3341"] },
      { group: "2027", n: 199, events: 99, rate: "0.4975", ci: ["0.4288", "0.5662"] },
      { group: "2028", n: 808, events: 408, rate: "0.5050", ci: ["0.4705", "0.5394"] },
    ],
    area_unknown: {
      n: 311,
      area_null: 222,
      area_zero_or_less: 89,
      closed_within_30_days: 173,
      closed_within_30_days_share: "0.5563",
    },
  },
};
CARD.by_floor_scale!.large.buckets[4]!.n = 15000; // 대형의 4회 이상 15,000 / 20,000 = 75.0%

// 가상 예시
const MATCH: SearchMatch = {
  measured_on: "2031-03-02",
  seed: 1,
  remeasure: false,
  population: 98765,
  sample_size: 1500,
  judged: { matched: 1401, rate: "0.9340", ci: ["0.9201", "0.9461"] },
  reference: { matched: 1350, rate: "0.9000", ci: ["0.8841", "0.9141"] },
  related_only: { count: 51, share: "0.0340" },
  failures: [
    { type: "keyword_error", count: 0, share: "0.0000" },
    { type: "transport_error", count: 0, share: "0.0000" },
    { type: "no_result", count: 60, share: "0.0400" },
    { type: "jibun_changed", count: 27, share: "0.0180" },
    { type: "other", count: 12, share: "0.0080" },
  ],
  by_open_year: [
    {
      band: "1999년 이전",
      n: 100,
      matched: 81,
      rate: "0.8100",
      ci: ["0.7201", "0.8701"],
      reference_rate: "0.7900",
    },
    {
      band: "2021년 이후",
      n: 900,
      matched: 891,
      rate: "0.9900",
      ci: ["0.9801", "0.9951"],
      reference_rate: "0.9800",
    },
    {
      band: "개업일 없음",
      n: 5,
      matched: 1,
      rate: "0.2000",
      ci: ["0.0401", "0.6201"],
      reference_rate: "0.2000",
    },
  ],
};

// 기준율 그룹(food3)의 업종 — 서버가 등록표에서 만드는 값과 같다 (docs/30 `base_rate_kinds`, T-132)
const BASE_RATE_KINDS = registryKinds().filter(
  (kind) => kind.code in CARD.sensitivity!.license_type,
);

const DATA: ModelCardData = {
  method_version: "2031.1.1",
  model_card: CARD,
  base_rate_kinds: BASE_RATE_KINDS,
  search_match: MATCH,
  coverage: null,
};

const KIND_TABLE = "참고: 인허가 종류별 (판정에 쓰지 않아요)";

function rowCells(table: HTMLElement): string[][] {
  return within(table)
    .getAllByRole("row")
    .slice(1)
    .map((row) => Array.from((row as HTMLTableRowElement).cells, (cell) => cell.textContent ?? ""));
}

function section(name: string): HTMLElement {
  return screen.getByRole("region", { name });
}

describe("방법론 페이지 (docs/40 §4.9)", () => {
  it("§4.9의 섹션을 모두 보여줘요", () => {
    render(<Methodology data={DATA} />);
    for (const name of [
      "데이터 출처와 기준일",
      "주소 검색으로 필지를 찾는 정확도",
      "자리(층)를 어떻게 정했나요",
      "과거 폐업 횟수와 3년 내 폐업",
      "폐업 처리가 몰린 날",
      "설정을 하나씩 바꿔 본 결과",
      "결과",
      "한계",
      "갱신 주기",
    ]) {
      expect(section(name)).toBeTruthy();
    }
  });

  it("검색 일치율: 판정용·참고용 값과 신뢰구간, 측정일·표본, 개업연도별, 지번 변경(추정)", () => {
    render(<Methodology data={DATA} />);
    const text = section("주소 검색으로 필지를 찾는 정확도").textContent ?? "";
    expect(text).toContain("93.4%");
    expect(text).toContain("(92.0~94.6%)");
    expect(text).toContain("90.0%");
    expect(text).toContain("(88.4~91.4%)");
    expect(text).toContain("2031년 3월 2일에 측정, 대상 기록 98,765건 중 1,500건");
    expect(text).toContain("51건(3.4%)");
    expect(text).toContain("1999년 이전 개업 기록은 81.0%, 2021년 이후 개업 기록은 99.0%였어요");
    expect(text).toContain("27건(1.8%)");
    expect(text).toContain("가를 수 없어요");
  });

  it("결과: 기준율 표, 로지스틱, 층 규모별 판정, 시군구 점그래프", () => {
    render(<Methodology data={DATA} />);
    const results = section("결과");
    const text = results.textContent ?? "";
    expect(text).toContain("대상 123,457건 중 3년 안에 폐업한 비율은 33.3%예요");
    expect(text).toContain("55.6%"); // 기준율 표 4회 이상
    expect(text).toContain("1.235배였어요(95% 신뢰구간 1.200~1.270, p 0.001 미만, 120,001건)");
    expect(text).toContain("점포가 많은 층(10곳 이상)에서는 검증 기준을 통과하지 못해서");
    expect(text).toContain("시군구 3곳 중 1곳에서 1회당 오즈비가 1보다 컸고");
    const plot = within(results).getByRole("list", { name: "시군구별 과거 폐업 1회당 오즈비" });
    expect(plot.textContent).toContain("1.432 (1.300~1.500, 5,001건)");
    expect(plot.textContent).toContain("다상구계산하지 못했어요 (12건)");
  });

  it("시간 외 검증 AUC와 '개별 예측력은 매우 작다'", () => {
    render(<Methodology data={DATA} />);
    const text = section("결과").textContent ?? "";
    expect(text).toContain("개별 예측력은 매우 작아요");
    expect(text).toContain("시간 외 검증 AUC가 0.571 → 0.579예요");
    expect(text).toContain("2005-2016년에 문을 연 가게로 모형을 만들고 2017-2024년");
    expect(text).toContain("가려내는 힘은 매우 작아요");
  });

  it("설정별 결과와 폐업 처리 몰린 날 세 가지 비교", () => {
    render(<Methodology data={DATA} />);
    const sensitivity = section("설정을 하나씩 바꿔 본 결과").textContent ?? "";
    expect(sensitivity).toContain("두 기준을 만족하지 못한 설정이 있어요.");
    expect(sensitivity).toContain("유지 안 됨");
    expect(sensitivity).toContain("60,006");
    const surge = section("폐업 처리가 몰린 날").textContent ?? "";
    for (const value of ["130,001", "122,002", "1.114", "1.133", "21.2%", "54.3%"]) {
      expect(surge).toContain(value);
    }
  });

  it("인허가 종류별 표: 행 순서·이름은 응답 base_rate_kinds의 name, 지금 문구 그대로 (T-132)", () => {
    render(<Methodology data={DATA} />);
    const rows = rowCells(screen.getByRole("table", { name: KIND_TABLE }));
    expect(rows.map(([name]) => name)).toEqual(["일반음식점", "휴게음식점", "제과점영업"]);
    // 값은 이름과 같은 종류의 결과다 (가상 응답: 일반 90,001 · 휴게 30,002 · 제과점 3,003)
    expect(rows.map((cells) => cells[1])).toEqual(["90,001", "30,002", "3,003"]);
    expect(rows.map((cells) => cells[4])).toEqual([
      "1.088 (1.078~1.098)",
      "1.199 (1.189~1.209)",
      "1.011 (1.001~1.021)",
    ]);
  });

  it("인허가 종류별 표는 응답이 준 순서대로 그리고, 결과가 없는 종류는 행을 그리지 않아요", () => {
    const [general, rest, bakery] = BASE_RATE_KINDS;
    const unlisted = { ...general!, code: "virtual_unlisted", name: "가상 예시 종류" };
    render(<Methodology data={{ ...DATA, base_rate_kinds: [bakery!, unlisted, rest!] }} />);
    const rows = rowCells(screen.getByRole("table", { name: KIND_TABLE }));
    expect(rows.map(([name, n]) => [name, n])).toEqual([
      ["제과점영업", "3,003"],
      ["휴게음식점", "30,002"],
    ]);
  });

  it("업종 이름이 없는 예전 응답(캐시)이면 종류별 표만 빠지고 페이지가 열려요", () => {
    const old = { ...DATA } as Partial<ModelCardData>;
    delete old.base_rate_kinds;
    render(<Methodology data={old as ModelCardData} />);
    expect(screen.queryByRole("table", { name: KIND_TABLE })).toBeNull();
    expect(section("설정을 하나씩 바꿔 본 결과").textContent).toContain("60,006");
  });

  it("한계·출처·갱신 주기의 숫자도 응답에서 만들어요", () => {
    render(<Methodology data={DATA} />);
    expect(section("한계").textContent).toContain("대상 20,000건 중 75.0%가 과거 폐업 4회 이상");
    // 데이터 규모(업종 목록)가 없으면 업종 수 없이 (docs/40 §4.9, T-111)
    expect(section("한계").textContent).toContain(
      "이력에는 위 업종의 인허가 기록만 있어요. 여기 없는 업종(옷가게·학원·사무실 등)이 있던 기간과 실제로 비어 있던 기간은 똑같이 빈 기간으로 보여서, 빈 기간이 그 자리가 비어 있었다는 뜻은 아니에요. 업종을 더해 봤지만 빈 기간이 있던 층 대부분은 그대로였어요. 폐업률 통계는 일반음식점·휴게음식점·제과점영업 기록만으로 계산해요.",
    );
    expect(section("데이터 출처와 기준일").textContent).toContain(
      "행정안전부 지방행정 인허가 데이터 중 서울 기록을 공공데이터포털에서 받아 써요. 영업 중인 곳과 폐업한 곳이 모두 들어 있어요. 폐업률 통계에는 그중 일반음식점·휴게음식점·제과점영업만 써요.",
    );
    expect(section("데이터 출처와 기준일").textContent).toContain(
      "통계 기준일은 2031년 4월 5일이에요(2031년 4월 데이터)",
    );
    expect(section("갱신 주기").textContent).toContain(
      "2031년 4월 데이터, 계산 방법 버전 2031.1.1",
    );
    expect(section("과거 폐업 횟수와 3년 내 폐업").textContent).toContain(
      "2005년 1월 1일부터 2028년 4월 6일까지 문을 연 가게 123,457건",
    );
  });

  it("실제 측정값을 하드코딩하지 않아요 (가상 응답에는 그 숫자가 없다)", () => {
    const { container } = render(<Methodology data={DATA} />);
    const text = container.textContent ?? "";
    // 2026-10 실제 값: 검색 판정용 95.85%·참고용 94.25%, 지번 변경 31건, AUC 0.619·0.624, OR 1.101
    for (const real of ["95.9%", "94.3%", "31건", "0.619", "0.624", "1.101", "250,131"]) {
      expect(text).not.toContain(real);
    }
  });

  it("아직 계산하지 않았으면 그렇게 말하고 정의·한계는 보여줘요", () => {
    render(
      <Methodology
        data={{
          method_version: null,
          model_card: null,
          base_rate_kinds: BASE_RATE_KINDS,
          search_match: null,
          coverage: null,
        }}
      />,
    );
    expect(section("주소 검색으로 필지를 찾는 정확도").textContent).toContain(
      "아직 계산하지 않았어요.",
    );
    expect(section("결과").textContent).toContain("아직 계산하지 않았어요.");
    expect(section("한계").textContent).toContain("신고된 사실만");
    expect(section("자리(층)를 어떻게 정했나요").textContent).toContain(
      "필지(지번) 하나의 층 하나",
    );
  });

  it("과거 폐업 횟수별 차트는 점 + 95% 구간 선이고 표에도 같은 값이 있어요 (T-109)", () => {
    render(<Methodology data={DATA} />);
    const results = section("결과");
    const plot = within(results).getByRole("list", {
      name: "과거 폐업 횟수별 3년 내 폐업률 차트",
    });
    const items = within(plot).getAllByRole("listitem");
    expect(items).toHaveLength(5);
    expect(items[4]!.textContent).toContain("4회 이상");
    expect(items[4]!.textContent).toContain("55.6% (30.0~40.0%, 1,000건)");
    expect(plot.querySelectorAll("[data-mark='point']")).toHaveLength(5);
    expect(plot.querySelectorAll("[data-mark='interval']")).toHaveLength(5);
    expect(results.querySelector("[data-mark='bar']")).toBeNull();
    const table = within(results).getByRole("table", {
      name: "과거 폐업 횟수별 3년 내 폐업률 (서울 전체, 기본 설정)",
    });
    expect(table.textContent).toContain("55.6%");
    expect(table.textContent).toContain("30.0~40.0%");
  });

  it("시간 외 검증 AUC 문장이 과거 폐업 차트 바로 뒤, 로지스틱보다 앞에 있어요 (ADR-005)", () => {
    render(<Methodology data={DATA} />);
    const results = section("결과");
    const plot = within(results).getByRole("list", {
      name: "과거 폐업 횟수별 3년 내 폐업률 차트",
    });
    const auc = within(results).getByRole("heading", { name: "개별 예측력은 매우 작아요" });
    const logit = within(results).getByRole("heading", { name: "로지스틱 회귀" });
    expect(plot.compareDocumentPosition(auc) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(auc.compareDocumentPosition(logit) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("속성별 차트: 층 위치·면적대·개업연도, n 200 미만 그룹은 차트·표에서 빠져요 (T-109)", () => {
    render(<Methodology data={DATA} />);
    const results = section("결과");
    const floor = within(results).getByRole("list", { name: "층 위치별 3년 내 폐업률 차트" });
    expect(
      within(floor)
        .getAllByRole("listitem")
        .map((li) => li.firstChild?.textContent),
    ).toEqual(["지하", "1층", "2층 이상"]);
    expect(floor.textContent).toContain("42.9% (41.7~44.0%, 7,001건)");
    expect(floor.querySelectorAll("[data-mark='point']")).toHaveLength(3);
    const area = within(results).getByRole("list", { name: "면적대별 3년 내 폐업률 차트" });
    expect(
      within(area)
        .getAllByRole("listitem")
        .map((li) => li.firstChild?.textContent),
    ).toEqual(["10평 미만", "10평 이상 20평 미만", "50평 이상"]);
    const year = within(results).getByRole("list", { name: "개업연도별 3년 내 폐업률 차트" });
    expect(
      within(year)
        .getAllByRole("listitem")
        .map((li) => li.firstChild?.textContent),
    ).toEqual(["2005년", "2028년"]);
    const text = results.textContent ?? "";
    expect(text).toContain("표본이 200건 미만인 2개 그룹은 뺐어요");
    expect(text).toContain("마지막 해는 2028년 4월 6일까지 문을 연 가게만 들어 있어요");
    expect(text).toContain("한 가지 속성으로만 나눈 비율이에요");
    expect(text).toContain("이 자리의 앞날을 예측하는 값이 아니에요");
    // 숨긴 그룹은 표에도 없다
    const table = within(results).getByRole("table", { name: "속성별 3년 내 폐업률 (서울 전체)" });
    expect(table.textContent).not.toContain("옥상");
    expect(table.textContent).not.toContain("2027");
    expect(table.textContent).toContain("64.6%");
    expect(results.querySelector("[data-mark='bar']")).toBeNull();
  });

  it("면적 미상은 차트에서 빠지고 표에 설명과 함께 남아요 (결과를 본 뒤 결정 2026-12-02)", () => {
    render(<Methodology data={DATA} />);
    const results = section("결과");
    const area = within(results).getByRole("list", { name: "면적대별 3년 내 폐업률 차트" });
    expect(area.textContent).not.toContain("면적 미상");
    const table = within(results).getByRole("table", { name: "속성별 3년 내 폐업률 (서울 전체)" });
    expect(table.textContent).toContain("면적 미상");
    expect(table.textContent).toContain("64.6%");
    expect(results.textContent).toContain(
      "면적 미상은 원본에 면적이 비었거나(222건) 0으로 적힌(89건) 기록이에요. 그중 55.6%가 문을 연 지 30일 안에 폐업해서, 면적대와 같은 줄에 놓고 비교하지 않았어요",
    );
  });

  it("한계: 면적 미상 기록도 기준율에 들어 있다는 한 줄을 응답에서 만들어요", () => {
    render(<Methodology data={DATA} />);
    expect(section("한계").textContent).toContain(
      "면적이 원본에 비었거나 0인 기록 311건(그중 55.6%가 30일 안에 폐업)도 과거 폐업 횟수별 기준율에 들어 있어요. 문을 연 지 얼마 안 돼 닫은 기록도 과거 폐업 횟수에 한 번으로 세요.",
    );
    cleanup();
    const attrs = CARD.by_attribute!;
    render(
      <Methodology
        data={{ ...DATA, model_card: { ...CARD, by_attribute: { ...attrs, area_unknown: null } } }}
      />,
    );
    expect(section("한계").textContent).not.toContain("면적이 원본에 비었거나");
  });

  it("속성별 값이 없는 옛 카드면 그 차트만 빠져요", () => {
    render(<Methodology data={{ ...DATA, model_card: { ...CARD, by_attribute: null } }} />);
    const results = section("결과");
    expect(
      within(results).queryByRole("list", { name: "층 위치별 3년 내 폐업률 차트" }),
    ).toBeNull();
    expect(results.textContent).toContain("속성별 폐업률은 아직 계산하지 않았어요.");
  });

  it("기록 수 계산 식을 응답에서 만들어요 (docs/30 record_breakdown)", () => {
    render(
      <Methodology
        data={{
          ...DATA,
          coverage: {
            record_count: 13,
            parcel_count: 2,
            data_as_of: "2031-04-05",
            record_breakdown: {
              total: 19,
              without_pnu: 2,
              no_fixed_place: 3,
              without_pnu_and_no_fixed_place: 1,
              suppressed: 2,
            },
            license_kinds: BASE_RATE_KINDS,
          },
        }}
      />,
    );
    expect(section("데이터 출처와 기준일").textContent).toContain(
      "전체 19건 − 필지 없음 2건 − 고정 자리 없음 3건 + 둘 다 1건 − 정정 요청으로 숨김 2건 = 이력에 보이는 기록 13건",
    );
  });

  it("출처·한계의 업종 목록은 응답 coverage.license_kinds·base_rate_kinds로 만들어요 (T-111, docs/40 §13.6)", () => {
    // 응답처럼 등록표에서 만든 값 — 이력에 보이는 종류 6개(가상 예시 조합), 통계는 기준율 그룹
    const shown = kindsFor([
      "general_restaurant",
      "rest_restaurant",
      "bakery",
      "beauty",
      "barber",
      "pc_room",
    ]);
    render(
      <Methodology
        data={{
          ...DATA,
          coverage: {
            record_count: 13,
            parcel_count: 2,
            data_as_of: "2031-04-05",
            record_breakdown: {
              total: 13,
              without_pnu: 0,
              no_fixed_place: 0,
              without_pnu_and_no_fixed_place: 0,
              suppressed: 0,
            },
            license_kinds: shown,
          },
        }}
      />,
    );
    // 출처는 원천 이름(데이터셋을 찾을 수 있게), 화면 이름이 원천 이름 안에 없으면 괄호로
    expect(section("데이터 출처와 기준일").textContent).toContain(
      "행정안전부 지방행정 인허가 데이터 중 서울의 6개 업종(일반음식점·휴게음식점·제과점영업·미용업·이용업·인터넷컴퓨터게임시설제공업(PC방))을 공공데이터포털에서 받아 써요. 영업 중인 곳과 폐업한 곳이 모두 들어 있어요. 폐업률 통계에는 그중 일반음식점·휴게음식점·제과점영업만 써요.",
    );
    const limits = section("한계").textContent ?? "";
    expect(limits).toContain("이력에는 위 6개 업종의 인허가 기록만 있어요.");
    expect(limits).toContain("폐업률 통계는 일반음식점·휴게음식점·제과점영업 기록만으로 계산해요.");
    // 이제 데이터에 있는 업종(미용실)은 빈 기간의 예로 쓰지 않는다
    expect(limits).not.toContain("미용실");
    expect(limits).not.toContain("식품 업소");
  }); // prettier-ignore

  it("계산 식 항목이 없는 예전 응답(캐시)이어도 페이지가 열려요", () => {
    const old = {
      record_count: 13,
      parcel_count: 2,
      data_as_of: "2031-04-05",
    } as unknown as NonNullable<ModelCardData["coverage"]>;
    render(<Methodology data={{ ...DATA, coverage: old }} />);
    expect(section("데이터 출처와 기준일").textContent).toContain(
      "기록 수: 아직 계산하지 않았어요.",
    );
  });

  it("데이터 규모가 없으면 계산 식 대신 아직 계산하지 않았다고 해요", () => {
    render(<Methodology data={DATA} />);
    const text = section("데이터 출처와 기준일").textContent ?? "";
    expect(text).toContain("기록 수: 아직 계산하지 않았어요.");
    expect(text).not.toContain("이력에 보이는 기록");
  });

  it("금지 표현을 쓰지 않아요 (docs/40 §6)", () => {
    const { container } = render(<Methodology data={DATA} />);
    const text = container.textContent ?? "";
    for (const banned of [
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
      "행정 일괄 정리",
    ]) {
      expect(text).not.toContain(banned);
    }
  });
});
