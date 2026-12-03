// @vitest-environment jsdom
/**
 * 업종 구역·층 페이지 업태 줄 (docs/40 §4.1·§4.4, docs/10 §7.6, T-119 수용 기준).
 * 업태 이름·숫자는 모두 가상 예시다 — 실제 값과 일부러 다르게 넣어 화면 숫자가 응답에서 나오는지 본다.
 */
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { BIZ_ROWS_SHOWN, FloorBizCounts, countByBiz } from "@/components/FloorBizCounts";
import { BizSection } from "@/components/home/BizSection";
import {
  BIZ_TEXT,
  closureRateView,
  survivalView,
  type BizCategoriesData,
  type BizCategoryItem,
} from "@/lib/biz";
import { DEFAULT_STATE, homeHref, parseHomeState, type HomeState } from "@/lib/home-state";
import type { PlaceRecord } from "@/lib/place";

afterEach(cleanup);

const A = "11110";
const B = "11140";

function item(name: string, patch: Partial<BizCategoryItem> = {}): BizCategoryItem {
  return {
    name,
    featured: false,
    is_other: false,
    rare_recent: false,
    closure_rate: {
      status: "ok",
      n: 500,
      rate: "0.4321",
      ci: ["0.3900", "0.4700"],
      opened_year_min: 2007,
      opened_year_max: 2021,
    },
    survival: {
      status: "ok",
      n: 600,
      median_days: 1461,
      ci_days: [1096, 1827],
      opened_year_min: 2007,
      opened_year_max: 2030,
    },
    open_now: { seoul: 70, by_region: { [A]: 30, [B]: 40 } },
    ...patch,
  };
}

// 응답 순서 = 칩 순서. 폐업률은 일부러 뒤섞어 넣는다(화면이 폐업률로 줄 세우지 않는지 본다)
const rateOf = (rate: string) => ({ ...item("x").closure_rate!, rate });
const DATA: BizCategoriesData = {
  parent: "11",
  method_version: "2099.1.1",
  evidence_key: "docs/10 §7.6",
  rate_basis: {
    snapshot_label: "2031-01",
    as_of: "2031-02-03",
    closure_cohort_from: "2005-01-01",
    closure_cohort_to: "2028-02-04",
    survival_cohort_from: "2005-01-01",
    survival_cohort_to: "2031-02-03",
    excluded_floor_scales: ["large"],
    min_n: 200,
  },
  count_basis: { data_as_of: "2031-02-03", recent_from: "2021-02-03" },
  region_codes: [A, B],
  categories: [
    item("가상밥집", { featured: true, closure_rate: rateOf("0.1000") }),
    item("가상찻집", { featured: true, closure_rate: rateOf("0.9000") }),
    item("가상빵집", { featured: true, closure_rate: rateOf("0.5000") }),
    item("가상국수", { featured: true }),
    item("가상분식", { featured: true }),
    item("기타", { is_other: true }),
    item("기타 가상휴게", { is_other: true }),
    item("나상옛업", { rare_recent: true }),
    item("다상작은", {
      closure_rate: { ...item("x").closure_rate!, status: "insufficient_sample", rate: null, ci: null, opened_year_min: null, opened_year_max: null, n: 199 },
      survival: { ...item("x").survival!, status: "insufficient_sample", median_days: null, ci_days: null, opened_year_min: null, opened_year_max: null, n: 199 },
    }),
    item("라상긴업", {
      survival: { ...item("x").survival!, status: "not_reached", median_days: null, ci_days: [2000, null] },
    }),
    item("편의점", {
      closure_rate: { ...item("x").closure_rate!, status: "excluded_from_base_rate", n: 0, rate: null, ci: null, opened_year_min: null, opened_year_max: null },
      survival: { ...item("x").survival!, status: "excluded_from_base_rate", n: 0, median_days: null, ci_days: null, opened_year_min: null, opened_year_max: null },
    }),
  ],
}; // prettier-ignore

const state = (patch: Partial<HomeState> = {}): HomeState => ({ ...DEFAULT_STATE, ...patch });

function renderSection(patch: Partial<HomeState> = {}, data: BizCategoriesData | null = DATA) {
  return render(<BizSection data={data} state={state(patch)} areaName="서울 전체" headingId="t" />);
}

describe("업종 칩 (docs/40 §4.1)", () => {
  it("응답 순서 그대로: 상위 5개 + 더 보기, 폐업률 순으로 줄 세우지 않아요", () => {
    renderSection();
    const top = within(screen.getByRole("list", { name: "업종 고르기" })).getAllByRole("link");
    expect(top.map((a) => a.textContent)).toEqual([
      "가상밥집",
      "가상찻집",
      "가상빵집",
      "가상국수",
      "가상분식",
    ]);
    const more = within(screen.getByRole("list", { name: "업종 더 보기" })).getAllByRole("link");
    expect(more.map((a) => a.textContent)).toEqual([
      "기타",
      "기타 가상휴게",
      "나상옛업",
      "다상작은",
      "라상긴업",
      "편의점",
    ]);
    expect(screen.getByText("업종 6개 더 보기")).toBeTruthy();
  });

  it("칩은 링크(?biz=) — JS 없이 고르고, 고른 칩은 aria-current와 글자로 보여요", () => {
    renderSection({ gu: A, biz: "가상찻집" });
    const chip = screen.getByRole("link", { name: /가상찻집/ });
    expect(chip.getAttribute("aria-current")).toBe("true");
    expect(chip.textContent).toContain("✓");
    expect(chip.getAttribute("href")).toBe(`/?gu=${A}`); // 다시 누르면 고르기 해제
    expect(screen.getByRole("link", { name: "가상밥집" }).getAttribute("href")).toBe(
      `/?gu=${A}&biz=${encodeURIComponent("가상밥집")}`,
    );
  });

  it("더 보기에 있는 업종을 고르면 더 보기가 열려 있어요", () => {
    const { container } = renderSection({ biz: "나상옛업" });
    expect(container.querySelector("details")!.open).toBe(true);
  });
});

describe("고른 업종의 값 (docs/10 §7.6)", () => {
  it("3년 내 폐업률·절반이 닫기까지·개업연도 범위·영업 중 수가 응답 값이에요", () => {
    const { container } = renderSection({ biz: "가상밥집" });
    const text = container.textContent ?? "";
    expect(text).toContain("10.0% (95% 신뢰구간 39.0~47.0%)");
    expect(text).toContain("2007~2021년 개업 기준");
    expect(text).toContain("4년 (95% 신뢰구간 3년~5년)");
    expect(text).toContain("2007~2030년 개업 기준");
    expect(text).toContain("서울 전체 지금 영업 중70곳");
    expect(text).toContain(BIZ_TEXT.openNowNote);
    expect(text).toContain("점포가 많은 층(10곳 이상) 기록은 뺐어요");
    expect(text).toContain("2031년 1월 데이터");
  });

  it("구를 고르면 그 구의 영업 중 수", () => {
    render(<BizSection data={DATA} state={state({ gu: B, biz: "가상밥집" })} areaName="가상나구" headingId="t" />); // prettier-ignore
    expect(document.body.textContent).toContain("가상나구 지금 영업 중40곳");
  });

  it("표본이 적으면 값 대신 '표본이 적어요'", () => {
    const { container } = renderSection({ biz: "다상작은" });
    const text = container.textContent ?? "";
    expect(screen.getAllByText(BIZ_TEXT.insufficient)).toHaveLength(2);
    expect(text).not.toMatch(/\d+\.\d%/);
  });

  it("절반이 닫히지 않았으면 문구, 구간 끝을 구할 수 없으면 '구할 수 없음'", () => {
    renderSection({ biz: "라상긴업" });
    expect(screen.getByText(BIZ_TEXT.notReached)).toBeTruthy();
    const view = survivalView({ ...item("x").survival!, ci_days: [1461, null] });
    expect(view.kind === "value" && view.ci).toBe("(95% 신뢰구간 4년~구할 수 없음)");
  });

  it("편의점은 '기준율 통계에서 빼는 업태예요', 기타·각주 설명", () => {
    renderSection({ biz: "편의점" });
    expect(screen.getAllByText(BIZ_TEXT.excluded)).toHaveLength(2);
    cleanup();
    renderSection({ biz: "기타" });
    expect(screen.getByText(BIZ_TEXT.other)).toBeTruthy();
    cleanup();
    renderSection({ biz: "기타 가상휴게" });
    expect(screen.getByText(BIZ_TEXT.other)).toBeTruthy();
    cleanup();
    renderSection({ biz: "나상옛업" });
    expect(screen.getByText(BIZ_TEXT.rareRecent)).toBeTruthy();
    expect(BIZ_TEXT.rareRecent).toBe(
      "이 업태 이름으로 최근 10년 안에 개업한 기록은 전체의 1% 미만이에요.",
    );
  });

  it("값 보기 도우미: 응답 값이 없으면 '아직 계산하지 않았어요'", () => {
    expect(closureRateView(null)).toEqual({ kind: "message", text: BIZ_TEXT.notYet });
    expect(survivalView(null).kind).toBe("message");
  });
});

describe("업종 구역 문구 (ADR-005, docs/40 §6)", () => {
  const BANNED = [
    "망한 자리",
    "위험",
    "대박",
    "추천",
    "하세요",
    "유망",
    "순위",
    "1위",
    "가장 높",
    "가장 낮",
    "보다 높",
    "보다 낮",
    "경쟁",
    "포화",
    "밀집",
    "수요",
    "100%",
    "무조건",
  ];
  it("예측·추천·순위·업종끼리 판정·밀집도 문구가 없어요", () => {
    for (const biz of DATA.categories.map((c) => c.name)) {
      const { container } = renderSection({ biz });
      const text = container.textContent ?? "";
      for (const banned of BANNED) expect(text, `${biz}: ${banned}`).not.toContain(banned);
      cleanup();
    }
  });

  it("자리표시 금지: 응답이 없으면 숫자가 없어요", () => {
    const { container } = renderSection({}, null);
    expect(container.textContent).toContain("업종 지표를 불러오지 못했어요");
    expect(container.textContent).not.toMatch(/\d/);
  });
});

describe("URL 상태 biz (T-119)", () => {
  it("응답에 있는 업태 이름만 받아요", () => {
    expect(parseHomeState({ biz: "가상밥집" }, [], ["가상밥집"]).biz).toBe("가상밥집");
    expect(parseHomeState({ biz: "없는업종" }, [], ["가상밥집"]).biz).toBeNull();
    expect(parseHomeState({ biz: "가상밥집" }, []).biz).toBeNull();
    expect(homeHref(DEFAULT_STATE, { biz: "가상 밥집", tab: "biz" })).toBe(
      "/?tab=biz&biz=%EA%B0%80%EC%83%81+%EB%B0%A5%EC%A7%91",
    );
  });
});

// ---- 층 페이지 같은 업태 기록 줄 ----

function record(id: number, biz: string | null, status: string): PlaceRecord {
  return {
    id,
    biz_name: `가상상호${id}`,
    biz_category: biz,
    status,
    opened_on: "2010-01-01",
    closed_on: status === "closed" ? "2012-01-01" : null,
    bulk_closure: false,
    ho_list: [],
  } as unknown as PlaceRecord;
}

describe("층 페이지 업태 줄 (docs/40 §4.4)", () => {
  it("기록 수 많은 순, 같으면 가나다순, 업태 빈 기록은 줄이 없어요", () => {
    const rows = countByBiz([
      record(1, "다방", "closed"),
      record(2, "한식", "open"),
      record(3, "한식", "closed"),
      record(4, "가상", "closed"),
      record(5, null, "closed"),
      record(6, "한식", "suspended"),
    ]);
    expect(rows.map((r) => [r.name, r.total])).toEqual([
      ["한식", 3],
      ["가상", 1],
      ["다방", 1],
    ]);
  });

  it("'이 층의 {업태} 기록 n건: 영업 중 a, 폐업 b' — 휴업은 있을 때만, 평가 문장 없음", () => {
    const { container } = render(
      <FloorBizCounts
        records={[record(1, "한식", "open"), record(2, "한식", "closed"), record(3, "분식", "closed")]}
      />,
    );
    const items = [...container.querySelectorAll("li")].map((li) => li.textContent);
    expect(items).toEqual(["이 층의 한식 기록 2건: 영업 중 1, 폐업 1", "이 층의 분식 기록 1건: 영업 중 0, 폐업 1"]);
    const text = container.textContent ?? "";
    for (const banned of ["많", "적", "위험", "추천", "망한", "흉지", "저주"]) {
      expect(text).not.toContain(banned);
    }
    cleanup();
    const { container: c2 } = render(<FloorBizCounts records={[record(1, "한식", "suspended")]} />);
    expect(c2.textContent).toContain("영업 중 0, 폐업 0, 휴업 1");
  }); // prettier-ignore

  it("처음 5줄, 나머지는 접어 둬요(details)", () => {
    const names = ["가", "나", "다", "라", "마", "바", "사"];
    const records = names.map((name, i) => record(i + 1, `업태${name}`, "closed"));
    const { container } = render(<FloorBizCounts records={records} />);
    const lists = container.querySelectorAll("ul");
    expect(lists[0]!.querySelectorAll("li")).toHaveLength(BIZ_ROWS_SHOWN);
    const details = container.querySelector("details")!;
    expect(details.open).toBe(false);
    expect(details.querySelectorAll("li")).toHaveLength(2);
    expect(details.textContent).toContain("업태 2개 더 보기");
  });

  it("업태가 있는 기록이 없으면 구역이 없어요", () => {
    const { container } = render(<FloorBizCounts records={[record(1, null, "open")]} />);
    expect(container.textContent).toBe("");
  });
});
