/**
 * 홈의 URL 상태 (docs/40 §4.1 "URL 상태", ADR-032 — 상태는 URL 하나).
 *
 * `gu`(응답 `regions`의 `code`), `tab`(`summary`|`area`), `view`(`map`|`table`).
 * 기본값은 URL에 쓰지 않고, 잘못된 값은 기본값(서울 전체)으로 본다 — 오류 화면을 만들지 않는다
 */

export const TABS = ["summary", "area"] as const;
export const VIEWS = ["map", "table"] as const;
export type HomeTab = (typeof TABS)[number];
export type HomeView = (typeof VIEWS)[number];

export interface HomeState {
  /** 고른 구 코드. `null`이면 서울 전체 */
  gu: string | null;
  tab: HomeTab;
  view: HomeView;
}

export const DEFAULT_STATE: HomeState = { gu: null, tab: "summary", view: "map" };

export type SearchParams = Record<string, string | string[] | undefined>;

function single(value: string | string[] | undefined): string | null {
  return typeof value === "string" ? value : null;
}

function oneOf<T extends string>(value: string | null, options: readonly T[], fallback: T): T {
  return value !== null && (options as readonly string[]).includes(value) ? (value as T) : fallback;
}

/** 쿼리 → 상태. `codes`는 응답의 구 코드 목록(응답이 없으면 빈 목록 — 구를 고를 수 없다) */
export function parseHomeState(params: SearchParams, codes: readonly string[]): HomeState {
  const gu = single(params.gu);
  return {
    gu: gu !== null && codes.includes(gu) ? gu : null,
    tab: oneOf(single(params.tab), TABS, DEFAULT_STATE.tab),
    view: oneOf(single(params.view), VIEWS, DEFAULT_STATE.view),
  };
}

/** 상태 → 홈 URL. 바꿀 값만 `patch`로 준다. 기본값은 쓰지 않는다 */
export function homeHref(state: HomeState, patch: Partial<HomeState> = {}): string {
  const next = { ...state, ...patch };
  const query = new URLSearchParams();
  if (next.gu !== null) query.set("gu", next.gu);
  if (next.tab !== DEFAULT_STATE.tab) query.set("tab", next.tab);
  if (next.view !== DEFAULT_STATE.view) query.set("view", next.view);
  const text = query.toString();
  return text ? `/?${text}` : "/";
}
