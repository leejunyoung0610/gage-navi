/**
 * 앱 아이콘·OG 이미지 (T-117 수용 기준, docs/40 §8·§12, ADR-032).
 * 만든 PNG 파일을 직접 읽어 확인한다 — 다시 만들 때는 `node scripts/make-icons.mjs` → `node scripts/make-og.mjs`
 * - 아이콘은 brand와 흰색(그리고 그 사이의 경계 흐림)만 쓴다. signal·옛 청록(#0f766e)은 없다
 * - maskable 아이콘의 핀은 가운데 안전 영역(지름 80%) 안에 있다
 * - apple-touch-icon은 투명도 없는 RGB
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { COLORS } from "@/lib/tokens";

import { readPng, type Png } from "./png";

const root = join(import.meta.dirname, "../..");
const OLD_TEAL = "#0f766e";

type Rgb = [number, number, number];
const rgb = (hex: string): Rgb => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)) as Rgb;
const BRAND = rgb(COLORS.brand);
const WHITE: Rgb = [255, 255, 255];

const dist = (p: Rgb, q: Rgb) => Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]);

/** brand–흰색 선분까지의 거리 (경계 흐림 화소는 두 색을 섞은 값이라 선분 위에 있다) */
function offPalette(p: Rgb): number {
  const d = WHITE.map((w, i) => w - BRAND[i]!) as Rgb;
  const len2 = d[0] ** 2 + d[1] ** 2 + d[2] ** 2;
  const t = Math.min(
    1,
    Math.max(0, d.reduce((s, di, i) => s + di * (p[i]! - BRAND[i]!), 0) / len2),
  );
  return dist(p, BRAND.map((b, i) => b + t * d[i]!) as Rgb);
}

function each(png: Png, fn: (x: number, y: number, px: [number, number, number, number]) => void) {
  for (let y = 0; y < png.height; y++)
    for (let x = 0; x < png.width; x++) fn(x, y, png.pixel(x, y));
}

const ICONS = [
  { file: "icon-192.png", size: 192, opaque: false },
  { file: "icon-512.png", size: 512, opaque: false },
  { file: "icon-maskable-192.png", size: 192, opaque: true },
  { file: "icon-maskable-512.png", size: 512, opaque: true },
  { file: "apple-touch-icon.png", size: 180, opaque: true },
] as const;

describe("앱 아이콘", () => {
  it.each(ICONS)("$file: 크기와 색(brand·흰색만)", ({ file, size, opaque }) => {
    const png = readPng(join(root, "public/icons", file));
    expect([png.width, png.height]).toEqual([size, size]);
    let brand = 0;
    let white = 0;
    let worst = 0;
    each(png, (_x, _y, [r, g, b, a]) => {
      if (opaque) expect(a).toBe(255);
      if (a < 128) return; // 거의 투명한 모서리 화소는 색 값이 부정확하다
      const p: Rgb = [r, g, b];
      worst = Math.max(worst, offPalette(p));
      if (dist(p, BRAND) <= 2) brand++;
      if (dist(p, WHITE) <= 2) white++;
    });
    expect(worst, "brand–흰색 밖의 색").toBeLessThanOrEqual(4);
    expect(brand, "brand 바탕").toBeGreaterThan(size * size * 0.4);
    expect(white, "흰 핀").toBeGreaterThan(size * size * 0.05);
  });

  it("apple-touch-icon은 투명도 채널이 없다(RGB)", () => {
    expect(readPng(join(root, "public/icons/apple-touch-icon.png")).colorType).toBe(2);
  });

  it.each([192, 512])("icon-maskable-%i: 핀이 안전 영역(지름 80%%) 안에 있다", (size) => {
    const png = readPng(join(root, `public/icons/icon-maskable-${size}.png`));
    const c = size / 2;
    const safe = 0.4 * size;
    let farthest = 0;
    each(png, (x, y, [r, g, b]) => {
      if (dist([r, g, b], BRAND) > 2)
        farthest = Math.max(farthest, Math.hypot(x + 0.5 - c, y + 0.5 - c));
    });
    expect(farthest).toBeGreaterThan(0);
    expect(farthest).toBeLessThanOrEqual(safe);
  });
});

describe("OG 이미지", () => {
  it.each(["home", "floor"])("%s.png: 소개 글자가 brand 색이고 옛 청록이 없다", (name) => {
    const png = readPng(join(root, "public/og", `${name}.png`));
    expect([png.width, png.height]).toEqual([1200, 630]);
    let brand = 0;
    let teal = 0;
    each(png, (_x, _y, [r, g, b]) => {
      if (dist([r, g, b], BRAND) <= 2) brand++;
      if (dist([r, g, b], rgb(OLD_TEAL)) <= 2) teal++;
    });
    expect(brand).toBeGreaterThan(1000);
    expect(teal).toBe(0);
  });
});

describe("이미지 스크립트의 색", () => {
  it.each(["scripts/make-icons.mjs", "scripts/make-og.mjs"])(
    "%s의 brand가 토큰과 같고 signal을 쓰지 않는다",
    (file) => {
      const src = readFileSync(join(root, file), "utf8").toLowerCase();
      expect(/brand:\s*"(#[0-9a-f]{6})"/.exec(src)?.[1]).toBe(COLORS.brand);
      expect(src).not.toContain(COLORS.signal);
      expect(src).not.toContain(OLD_TEAL);
    },
  );
});
