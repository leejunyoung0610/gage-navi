/**
 * 디자인 토큰의 테스트용 사본 (ADR-032). 정본은 app/globals.css의 @theme이고,
 * 값이 같은지는 tests/unit/tokens.test.ts가 파일을 읽어 비교한다.
 * 화면 코드는 Tailwind 클래스(bg-brand 등)로 쓰고, 이 파일은 CSS 밖에서 색이 필요한 곳(themeColor·manifest)과 테스트만 쓴다.
 */

export const COLORS = {
  ink: "#13251d",
  muted: "#52665c",
  faint: "#63756c",
  line: "#e1e8e4",
  surface: "#f5f8f6",
  raised: "#ffffff",
  chip: "#eef3f0",
  brand: "#0b3d2e",
  "brand-hover": "#22614a",
  signal: "#c8f169",
  "on-brand-muted": "#a7c4b8",
  "map-1": "#d4e6dc",
  "map-2": "#86b29c",
  "map-3": "#1f5844",
  closed: "#b7c9bf",
  bulk: "#b45309",
  danger: "#b91c1c",
} as const;

export type ColorToken = keyof typeof COLORS;

/** 글자 크기(px) — @theme에는 rem(16px 기준)으로 있다 */
export const TEXT_SIZES_PX = {
  xs: 13,
  sm: 15,
  base: 17,
  xl: 20,
  "2xl": 24,
  headline: 28,
  "3xl": 32,
  display: 44,
} as const;

/**
 * 크기별 자간(em, T-141). 본문 크기(13~17px)는 0 — @theme에 자간 값이 없다.
 * 20px부터 좁힌다(docs/40 §1.1)
 */
export const TEXT_TRACKING_EM = {
  xl: -0.01,
  "2xl": -0.02,
  headline: -0.02,
  "3xl": -0.025,
  display: -0.03,
} as const;

export const FONT_WEIGHTS = { normal: 400, medium: 500, semibold: 600, bold: 700 } as const;

/** 폭(rem) */
export const CONTAINERS_REM = { page: 45, wide: 72.5 } as const;

/**
 * 글자 색 × 배경 색 쌍 — 실제로 화면에 쓰는 것 전부(T-123 수용 기준, 대비 4.5:1 이상).
 * map-*·on-brand-muted 쌍은 홈 지도(T-121)에서 쓴다(ADR-032: 진초록 위 보조 글씨). 지도 칸 글자는 T-141부터
 * 밝은 두 칸(map-1·2)은 ink, 진한 칸(map-3)은 흰색이다.
 * signal은 글자 색으로 쓰지 않으므로 여기에 없다. 새 글자 색·배경을 쓰면 여기에 쌍을 더한다.
 */
export const TEXT_PAIRS: ReadonlyArray<readonly [text: ColorToken, background: ColorToken]> = [
  ["ink", "raised"],
  ["ink", "surface"],
  ["ink", "chip"],
  ["muted", "raised"],
  ["muted", "surface"],
  ["muted", "chip"],
  ["faint", "raised"],
  ["faint", "surface"],
  ["brand", "raised"],
  ["brand", "surface"],
  ["brand", "chip"],
  ["brand-hover", "raised"],
  ["bulk", "raised"],
  ["bulk", "surface"],
  ["danger", "raised"],
  ["raised", "brand"],
  ["raised", "brand-hover"],
  ["on-brand-muted", "brand"],
  // 필지 화면 층별 안내판(T-141): 지하 줄은 ink 바탕, 올렸을 때 지상 줄도 ink
  ["raised", "ink"],
  ["on-brand-muted", "ink"],
  ["ink", "map-1"],
  ["ink", "map-2"],
  ["raised", "map-3"],
];

/** WCAG 2.1 상대 휘도 대비 */
export function contrastRatio(a: string, b: string): number {
  const lum = (hex: string) => {
    const [r, g, bl] = [1, 3, 5].map((i) => {
      const v = parseInt(hex.slice(i, i + 2), 16) / 255;
      return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
    }) as [number, number, number];
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
  };
  const [x, y] = [lum(a), lum(b)];
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}
