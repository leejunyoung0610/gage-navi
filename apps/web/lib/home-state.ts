/**
 * 홈의 URL 상태 (docs/40 §4.1 "URL 상태", ADR-032 — 상태는 URL 하나).
 *
 * `gu`(응답 `regions`의 `code`), `tab`(`summary`|`area`), `view`(`map`|`table`),
 * `pin`(비교에 담은 구 코드, 담은 순서대로 되풀이 — 최대 3곳, T-125),
 * `biz`(고른 업종 — 업종 응답의 업태 이름 중 하나, T-119).
 * 기본값은 URL에 쓰지 않고, 잘못된 값은 기본값(서울 전체)으로 본다 — 오류 화면을 만들지 않는다
 */

export const TABS = ["summary", "area", "biz"] as const;
export const VIEWS = ["map", "table"] as const;
export type HomeTab = (typeof TABS)[number];
export type HomeView = (typeof VIEWS)[number];

export interface HomeState {
  /** 고른 구 코드. `null`이면 서울 전체 */
  gu: string | null;
  tab: HomeTab;
  view: HomeView;
  /** 비교에 담은 구 코드, 담은 순서 그대로(정렬·순위 없음 — ADR-005). 최대 `MAX_PINS` */
  pins: readonly string[];
  /** 고른 업종(원문 업태 이름). `null`이면 고르지 않음 (T-119) */
  biz: string | null;
}

export const DEFAULT_STATE: HomeState = {
  gu: null,
  tab: "summary",
  view: "map",
  pins: [],
  biz: null,
};

/** 비교는 최대 3곳 (docs/40 §4.1, T-125) */
export const MAX_PINS = 3;

export type SearchParams = Record<string, string | string[] | undefined>;

function single(value: string | string[] | undefined): string | null {
  return typeof value === "string" ? value : null;
}

function oneOf<T extends string>(value: string | null, options: readonly T[], fallback: T): T {
  return value !== null && (options as readonly string[]).includes(value) ? (value as T) : fallback;
}

function many(value: string | string[] | undefined): string[] {
  if (value === undefined) return [];
  return typeof value === "string" ? [value] : value;
}

/** `pin` 쿼리 → 응답에 있는 구 코드만, 중복 없이, 담은 순서로 앞에서부터 최대 3곳 */
export function parsePins(
  value: string | string[] | undefined,
  codes: readonly string[],
): string[] {
  const pins: string[] = [];
  for (const code of many(value)) {
    if (pins.length >= MAX_PINS) break;
    if (codes.includes(code) && !pins.includes(code)) pins.push(code);
  }
  return pins;
}

/**
 * 쿼리 → 상태. `codes`는 응답의 구 코드 목록(응답이 없으면 빈 목록 — 구를 고를 수 없다),
 * `bizNames`는 업종 응답의 업태 이름 목록(없으면 업종을 고를 수 없다)
 */
export function parseHomeState(
  params: SearchParams,
  codes: readonly string[],
  bizNames: readonly string[] = [],
): HomeState {
  const gu = single(params.gu);
  const biz = single(params.biz);
  return {
    gu: gu !== null && codes.includes(gu) ? gu : null,
    tab: oneOf(single(params.tab), TABS, DEFAULT_STATE.tab),
    view: oneOf(single(params.view), VIEWS, DEFAULT_STATE.view),
    pins: parsePins(params.pin, codes),
    biz: biz !== null && bizNames.includes(biz) ? biz : null,
  };
}

/** 상태 → 홈 URL. 바꿀 값만 `patch`로 준다. 기본값은 쓰지 않는다 */
export function homeHref(state: HomeState, patch: Partial<HomeState> = {}): string {
  const next = { ...state, ...patch };
  const query = new URLSearchParams();
  if (next.gu !== null) query.set("gu", next.gu);
  if (next.tab !== DEFAULT_STATE.tab) query.set("tab", next.tab);
  if (next.view !== DEFAULT_STATE.view) query.set("view", next.view);
  for (const pin of next.pins) query.append("pin", pin);
  if (next.biz !== null) query.set("biz", next.biz);
  const text = query.toString();
  return text ? `/?${text}` : "/";
}

/** 비교에 담은 링크 (끝에 더한다). 이미 담았거나 3곳이 찼으면 `null` */
export function pinHref(state: HomeState, code: string): string | null {
  if (state.pins.includes(code) || state.pins.length >= MAX_PINS) return null;
  return homeHref(state, { pins: [...state.pins, code] });
}

/** 비교에서 뺀 링크 (나머지 순서는 그대로) */
export function unpinHref(state: HomeState, code: string): string {
  return homeHref(state, { pins: state.pins.filter((pin) => pin !== code) });
}
