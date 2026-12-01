/**
 * 홈 데이터 (docs/40 §4.1, T-107).
 *
 * 데이터 규모·기준일은 `/stats/model-card`의 `coverage`(docs/30)에서 읽는다. 숫자를 하드코딩하지 않는다.
 * 홈은 요청 때 렌더하고 API 응답만 1일 캐시한다(방법론과 같은 방식, docs/40 §2).
 */
import { apiBaseUrl } from "@/lib/api-base";
import type { components } from "@/lib/api/types";
import { METHODOLOGY_REVALIDATE_SECONDS } from "@/lib/methodology";

export type Coverage = components["schemas"]["Coverage"];

/**
 * 예시 자리 (docs/40 §4.1). 기준을 만족한 후보 3곳 중 사용자가 골랐다(2026-12-01, docs/80 T-107).
 * 링크에는 주소만 쓴다(상호 없음)
 */
export const EXAMPLE_PLACE = {
  href: "/place/1144012000102470022/1",
  label: "마포구 서교동 247-22 1층",
} as const;

/** 홈은 API가 없어도 열려야 하므로 오류는 `null`로 바꾼다(숫자 자리에 "아직 계산하지 않았어요") */
export async function fetchCoverage(): Promise<Coverage | null> {
  try {
    const response = await fetch(`${apiBaseUrl()}/api/v1/stats/model-card`, {
      next: { revalidate: METHODOLOGY_REVALIDATE_SECONDS },
    });
    if (!response.ok) return null;
    const body = (await response.json()) as { data: { coverage?: Coverage | null } };
    return body.data.coverage ?? null;
  } catch {
    return null;
  }
}
