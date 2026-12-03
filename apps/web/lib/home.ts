/**
 * 홈 데이터 (docs/40 §4.1, T-107·T-121).
 *
 * 데이터 규모·기준일은 `/stats/model-card`의 `coverage`, 층 규모별 기준율은 `model_card.by_floor_scale`,
 * 구별 지표는 `/stats/regions`(docs/30)에서 읽는다. 숫자를 하드코딩하지 않는다.
 * 홈은 요청 때 렌더하고 API 응답만 캐시한다(모형 카드 1일, 구별 지표 5분 — docs/40 §2).
 */
import { apiBaseUrl } from "@/lib/api-base";
import type { components } from "@/lib/api/types";
import { METHODOLOGY_REVALIDATE_SECONDS } from "@/lib/methodology";
import { HOME_REGION_LEVEL, type RegionsData } from "@/lib/regions";

export type Coverage = components["schemas"]["Coverage"];
type ModelCardData = components["schemas"]["ModelCardData"];

/**
 * 예시 자리 (docs/40 §4.1). 기준을 만족한 후보 3곳 중 사용자가 골랐다(2026-12-01, docs/80 T-107).
 * 링크에는 주소만 쓴다(상호 없음)
 */
export const EXAMPLE_PLACE = {
  href: "/place/1144012000102470022/1",
  label: "마포구 서교동 247-22 1층",
} as const;

export type FloorScaleOut = components["schemas"]["FloorScaleOut"];
export type DataOut = components["schemas"]["DataOut"];

/** 홈이 모형 카드에서 쓰는 값: 데이터 규모(T-107)와 층 규모별 기준율(docs/40 §4.1 기준율 구역) */
export interface HomeCard {
  coverage: Coverage | null;
  byFloorScale: FloorScaleOut | null;
  /** 기준율의 스냅샷·기준일 (ADR-004) */
  data: Pick<DataOut, "snapshot_label" | "as_of"> | null;
}

const EMPTY_CARD: HomeCard = { coverage: null, byFloorScale: null, data: null };

/** 구별 지표 응답 캐시: API의 `Cache-Control: max-age=300`과 같다 (docs/40 §2, T-121) */
export const REGIONS_REVALIDATE_SECONDS = 300;

/** 홈은 API가 없어도 열려야 하므로 오류는 빈 값으로 바꾼다(숫자 자리에 "아직 계산하지 않았어요") */
export async function fetchHomeCard(): Promise<HomeCard> {
  try {
    const response = await fetch(`${apiBaseUrl()}/api/v1/stats/model-card`, {
      next: { revalidate: METHODOLOGY_REVALIDATE_SECONDS },
    });
    if (!response.ok) return EMPTY_CARD;
    const body = (await response.json()) as { data: ModelCardData };
    const card = body.data.model_card;
    return {
      coverage: body.data.coverage ?? null,
      byFloorScale: card?.by_floor_scale ?? null,
      data: card ? { snapshot_label: card.data.snapshot_label, as_of: card.data.as_of } : null,
    };
  } catch {
    return EMPTY_CARD;
  }
}

/** 구별 지표 (docs/30 `GET /stats/regions`). 읽지 못하면 `null` — 가짜 숫자를 그리지 않는다 */
export async function fetchRegions(): Promise<RegionsData | null> {
  const { level, parent } = HOME_REGION_LEVEL;
  try {
    const response = await fetch(
      `${apiBaseUrl()}/api/v1/stats/regions?level=${level}&parent=${parent}`,
      { next: { revalidate: REGIONS_REVALIDATE_SECONDS } },
    );
    if (!response.ok) return null;
    return ((await response.json()) as { data: RegionsData }).data;
  } catch {
    return null;
  }
}
