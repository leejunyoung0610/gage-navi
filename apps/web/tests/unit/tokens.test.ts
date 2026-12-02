/**
 * 디자인 토큰 (T-123 수용 기준, ADR-032).
 * - globals.css @theme와 lib/tokens.ts 사본이 같다(파일을 읽어 비교)
 * - 실제로 쓰는 글자 색 × 배경 색 쌍이 모두 4.5:1 이상, signal은 글자 색이 아니다
 * - 화면 코드가 토큰 밖 색·크기를 쓰지 않는다
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import {
  COLORS,
  CONTAINERS_REM,
  contrastRatio,
  FONT_WEIGHTS,
  TEXT_PAIRS,
  TEXT_SIZES_PX,
} from "@/lib/tokens";

const root = join(import.meta.dirname, "../..");
const css = readFileSync(join(root, "app/globals.css"), "utf8");
const theme = /@theme\s*\{([\s\S]*?)\n\}/.exec(css)?.[1] ?? "";

function themeVars(prefix: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const m of theme.matchAll(new RegExp(`--${prefix}-([a-z0-9-]+):\\s*([^;]+);`, "g"))) {
    const [, name = "", value = ""] = m;
    if (!name.includes("--")) out[name] = value.trim();
  }
  return out;
}

function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sourceFiles(path);
    return /\.(tsx|ts)$/.test(name) ? [path] : [];
  });
}
const sources = [...sourceFiles(join(root, "app")), ...sourceFiles(join(root, "components"))].map(
  (path) => ({ path, text: readFileSync(path, "utf8") }),
);

describe("globals.css @theme와 lib/tokens.ts", () => {
  it("색이 같다", () => {
    expect(themeVars("color")).toEqual(COLORS);
  });

  it("글자 크기가 같고, 8개 밖의 Tailwind 기본 크기는 비운다", () => {
    expect(theme).toContain("--text-*: initial;");
    const sizes = Object.fromEntries(
      Object.entries(themeVars("text")).map(([k, v]) => [k, Number(v.replace("rem", "")) * 16]),
    );
    expect(sizes).toEqual(TEXT_SIZES_PX);
  });

  it("굵기가 같다(400~700)", () => {
    expect(theme).toContain("--font-weight-*: initial;");
    const weights = Object.fromEntries(
      Object.entries(themeVars("font-weight")).map(([k, v]) => [k, Number(v)]),
    );
    expect(weights).toEqual(FONT_WEIGHTS);
  });

  it("폭이 같다(page 45rem, wide 72.5rem)", () => {
    const widths = Object.fromEntries(
      Object.entries(themeVars("container")).map(([k, v]) => [k, Number(v.replace("rem", ""))]),
    );
    expect(widths).toEqual(CONTAINERS_REM);
  });
});

describe("글자 색 대비 (WCAG AA 4.5:1)", () => {
  it.each(TEXT_PAIRS.map(([fg, bg]) => [fg, bg, contrastRatio(COLORS[fg], COLORS[bg])] as const))(
    "%s 글자 / %s 배경 — %f:1",
    (_fg, _bg, ratio) => {
      expect(ratio).toBeGreaterThanOrEqual(4.5);
    },
  );

  it("지도 칸 위 흰 글씨와 진초록 위 보조 글씨가 목록에 있다", () => {
    const keys = TEXT_PAIRS.map(([fg, bg]) => `${fg}/${bg}`);
    expect(keys).toEqual(
      expect.arrayContaining([
        "raised/map-1",
        "raised/map-2",
        "raised/map-3",
        "on-brand-muted/brand",
      ]),
    );
  });

  it("signal은 글자 색 쌍에 없다", () => {
    expect(TEXT_PAIRS.some(([fg]) => fg === "signal")).toBe(false);
    for (const { path, text } of sources) {
      expect(text, path).not.toMatch(/\btext-signal\b/);
    }
  });

  it("화면 코드가 쓰는 글자 색은 모두 대비 쌍 목록에 있다", () => {
    const listed = new Set(TEXT_PAIRS.map(([fg]) => fg));
    const colorNames = Object.keys(COLORS).join("|");
    const used = new Set<string>();
    for (const { text } of sources) {
      for (const m of text.matchAll(new RegExp(`\\btext-(${colorNames})\\b(?!-)`, "g"))) {
        used.add(m[1] ?? "");
      }
    }
    expect([...used].filter((c) => !listed.has(c as keyof typeof COLORS))).toEqual([]);
  });

  it("bulk는 폐업 막대(closed)·영업 막대(brand)와 명도로도 구별된다(대비 2:1 이상)", () => {
    expect(contrastRatio(COLORS.bulk, COLORS.closed)).toBeGreaterThanOrEqual(2);
    expect(contrastRatio(COLORS.bulk, COLORS.brand)).toBeGreaterThanOrEqual(2);
  });

  it("brand-hover는 brand와 눈에 보이게 다르다(대비 1.5:1 이상)", () => {
    expect(contrastRatio(COLORS["brand-hover"], COLORS.brand)).toBeGreaterThanOrEqual(1.5);
  });
});

describe("화면 코드는 토큰만 쓴다 (ADR-032)", () => {
  const PALETTE =
    /\b(?:bg|text|border|ring|outline|fill|stroke|divide|from|to)-(?:white|slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)(?:-\d{2,3})?\b/g;

  it("Tailwind 기본 팔레트 색을 쓰지 않는다(예외: 시트 가림막 bg-black/40)", () => {
    const found = sources.flatMap(({ path, text }) =>
      [...text.matchAll(PALETTE)].map((m) => `${path.slice(root.length)}: ${m[0]}`),
    );
    expect(found).toEqual([]);
  });

  // 연대기 빈 기간 빗금(#d4d4d4)은 맞는 토큰이 없어 남겨 두고 제안 티켓으로 올렸다(T-123 PR)
  const KNOWN_HEX = new Set(["/components/FloorChronicle.tsx: #d4d4d4"]);

  it("16진수 색을 코드에 박지 않는다(알려진 예외 1곳)", () => {
    const found = sources.flatMap(({ path, text }) =>
      [...text.matchAll(/#[0-9a-fA-F]{6}\b/g)].map((m) => `${path.slice(root.length)}: ${m[0]}`),
    );
    expect(found.filter((f) => !KNOWN_HEX.has(f))).toEqual([]);
  });
});
