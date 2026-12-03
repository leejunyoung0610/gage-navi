/**
 * 업종별 지표 화면 (docs/40 §4.1 업종 칩, docs/10 §7.6, docs/30 `GET /stats/biz-categories`, T-119).
 *
 * 숫자는 모두 응답에서 만든다. 업종 순서는 응답 순서(칩 규칙) 그대로 — 폐업률·생존 기간으로
 * 줄 세우지 않고 업종끼리 높다·낮다를 판정하지 않는다(ADR-005)
 */
import { apiBaseUrl } from "@/lib/api-base";
import type { components } from "@/lib/api/types";
import { daysToMonths, formatMonths, formatRate, formatRateCi } from "@/lib/format";
import { REGIONS_REVALIDATE_SECONDS } from "@/lib/home";

type Schemas = components["schemas"];
export type BizCategoriesData = Schemas["BizCategoriesData"];
export type BizCategoryItem = Schemas["BizCategoryItem"];
export type BizClosureRate = Schemas["BizClosureRateItem"];
export type BizSurvival = Schemas["BizSurvivalItem"];

export const BIZ_TEXT = {
  insufficient: "표본이 적어요",
  notYet: "아직 계산하지 않았어요",
  excluded: "기준율 통계에서 빼는 업태예요",
  notReached: "아직 절반이 닫히지 않았어요",
  unknownEnd: "구할 수 없음",
  other: "원천 분류상 기타예요",
  rareRecent: "최근 10년 동안 이 업태 이름으로 신고된 기록이 거의 없어요(1% 미만).",
  reference:
    "참고 통계예요. 업종이나 지역 구성 차이를 맞추지 않은 값이고, 이 업종으로 새로 열 가게의 앞날을 예측하지 않아요.",
  openNowNote: "인허가 기록을 센 값이에요.",
} as const;

/** 업종 응답 (docs/30). 읽지 못하면 `null` — 가짜 숫자를 그리지 않는다 */
export async function fetchBizCategories(): Promise<BizCategoriesData | null> {
  try {
    const response = await fetch(`${apiBaseUrl()}/api/v1/stats/biz-categories?parent=11`, {
      next: { revalidate: REGIONS_REVALIDATE_SECONDS },
    });
    if (!response.ok) return null;
    return ((await response.json()) as { data: BizCategoriesData }).data;
  } catch {
    return null;
  }
}

/** "2005~2023년 개업 기준" (응답의 실제 개업연도 범위) */
export function openedYearsText(min: number | null, max: number | null): string | null {
  if (min === null || max === null) return null;
  return min === max ? `${min}년 개업 기준` : `${min}~${max}년 개업 기준`;
}

/** 일수 → "{x}년 {y}개월" (docs/40 §4.4 영업기간 중앙값과 같은 바꿈) */
export function durationText(days: number): string {
  return formatMonths(daysToMonths(days));
}

export type RateView =
  | { kind: "value"; rate: string; ci: string; years: string | null }
  | { kind: "message"; text: string };

export function closureRateView(value: BizClosureRate | null): RateView {
  if (value === null) return { kind: "message", text: BIZ_TEXT.notYet };
  if (value.status === "excluded_from_base_rate")
    return { kind: "message", text: BIZ_TEXT.excluded };
  if (value.status !== "ok" || value.rate === null || value.ci === null)
    return { kind: "message", text: BIZ_TEXT.insufficient };
  return {
    kind: "value",
    rate: formatRate(value.rate),
    ci: formatRateCi(value.ci),
    years: openedYearsText(value.opened_year_min, value.opened_year_max),
  };
}

export type SurvivalView =
  | { kind: "value"; median: string; ci: string; years: string | null }
  | { kind: "message"; text: string; years: string | null };

export function survivalView(value: BizSurvival | null): SurvivalView {
  if (value === null) return { kind: "message", text: BIZ_TEXT.notYet, years: null };
  if (value.status === "excluded_from_base_rate")
    return { kind: "message", text: BIZ_TEXT.excluded, years: null };
  if (value.status === "insufficient_sample")
    return { kind: "message", text: BIZ_TEXT.insufficient, years: null };
  const years = openedYearsText(value.opened_year_min, value.opened_year_max);
  if (value.status === "not_reached" || value.median_days === null)
    return { kind: "message", text: BIZ_TEXT.notReached, years };
  const [low, high] = value.ci_days ?? [null, null];
  const end = (days: number | null | undefined) =>
    days === null || days === undefined ? BIZ_TEXT.unknownEnd : durationText(days);
  return {
    kind: "value",
    median: durationText(value.median_days),
    ci: `(95% 신뢰구간 ${end(low)}~${end(high)})`,
    years,
  };
}
