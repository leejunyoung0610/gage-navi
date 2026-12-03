// 앱 아이콘 5장을 만든다 (docs/40 §8·§12, T-117). `node scripts/make-icons.mjs` 뒤에 `node scripts/make-og.mjs`
// (OG 이미지가 icon-512.png를 쓴다).
//
// - 파비콘 겸 manifest "any": icon-192.png, icon-512.png — 둥근 사각형, 모서리 밖은 투명
// - manifest "maskable": icon-maskable-192.png, icon-maskable-512.png — 바탕을 꽉 채우고, 그림은 가운데
//   안전 영역(지름 80%) 안에 둔다. 넘으면 이 스크립트가 멈춘다
// - apple-touch-icon.png(180) — 바탕을 꽉 채운 RGB, 투명도 채널 없음(iOS가 모서리를 직접 깎는다)
//
// 색은 brand와 흰색만 쓴다(ADR-032 — signal은 화면의 선택 표시 전용이라 아이콘에 쓰지 않는다).
// 모양을 바꿀 때는 COLOR와 art()만 고친다. 검사는 tests/unit/icons.test.ts가 만든 PNG를 읽어서 한다.
import { writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { deflateSync } from "node:zlib";

import { chromium } from "@playwright/test";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");

/** 색 — lib/tokens.ts의 brand와 같아야 한다(tests/unit/icons.test.ts가 비교) */
const COLOR = { brand: "#0b3d2e", fg: "#ffffff" };

/**
 * 그림: 위치 핀. 크기 1 = 핀 머리 반지름. 좌표 원점은 핀 전체(머리 위 끝 ~ 아래 꼭짓점)의 가운데라서
 * 원점에서 가장 먼 점까지 거리는 `art.extent`다. 반환값은 SVG 요소 문자열
 */
function art(fill) {
  const tip = 2; // 머리 중심에서 꼭짓점까지(반지름 배수)
  const hole = 0.42; // 가운데 구멍 반지름
  const cy = -(tip - 1) / 2; // 머리 중심 y — 핀 전체(위 -1, 아래 tip)를 원점에 맞춘다
  const s = Math.sqrt(1 - 1 / tip ** 2); // 꼭짓점에서 그은 접선이 머리에 닿는 점
  const c = 1 / tip;
  const d = [
    `M 0 ${cy + tip}`,
    `L ${-s} ${cy + c}`,
    `A 1 1 0 1 1 ${s} ${cy + c}`,
    "Z",
    `M ${hole} ${cy}`,
    `A ${hole} ${hole} 0 1 0 ${-hole} ${cy}`,
    `A ${hole} ${hole} 0 1 0 ${hole} ${cy}`,
    "Z",
  ].join(" ");
  return `<path fill="${fill}" fill-rule="evenodd" d="${d}"/>`;
}
art.extent = 1.5; // (1 + tip) / 2

/** 아이콘 종류: 그림 크기(아이콘 한 변 대비 핀 머리 반지름), 바탕 모서리 반지름(한 변 대비) */
const KINDS = {
  any: { scale: 0.22, radius: 0.2, opaque: false },
  maskable: { scale: 0.17, radius: 0, opaque: true },
  apple: { scale: 0.2, radius: 0, opaque: true },
};

const FILES = [
  { file: "icon-192.png", size: 192, kind: "any" },
  { file: "icon-512.png", size: 512, kind: "any" },
  { file: "icon-maskable-192.png", size: 192, kind: "maskable" },
  { file: "icon-maskable-512.png", size: 512, kind: "maskable" },
  { file: "apple-touch-icon.png", size: 180, kind: "apple" },
];

/** maskable 안전 영역: 가운데 지름 80% 원 (W3C Manifest — maskable icon safe zone) */
const SAFE_ZONE = 0.4;

function svg(size, { scale, radius }) {
  const r = scale * size;
  if (scale * art.extent > SAFE_ZONE)
    throw new Error(`그림이 안전 영역(지름 80%)을 넘어요: ${scale}`);
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}">
<rect width="${size}" height="${size}" rx="${radius * size}" fill="${COLOR.brand}"/>
<g transform="translate(${size / 2} ${size / 2}) scale(${r})">${art(COLOR.fg)}</g>
</svg>`;
}

// PNG 인코딩(8비트, 필터 없음). RGB(색 형식 2)면 투명도 채널을 뺀다
const CRC_TABLE = Array.from({ length: 256 }, (_, n) => {
  let c = n;
  for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  return c >>> 0;
});
function crc32(buf) {
  let c = 0xffffffff;
  for (const b of buf) c = CRC_TABLE[(c ^ b) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}
function chunk(type, data) {
  const len = Buffer.alloc(4);
  len.writeUInt32BE(data.length);
  const body = Buffer.concat([Buffer.from(type, "ascii"), data]);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(body));
  return Buffer.concat([len, body, crc]);
}
function encodePng(size, rgba, opaque) {
  const bpp = opaque ? 3 : 4;
  const raw = Buffer.alloc((size * bpp + 1) * size);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const i = (y * size + x) * 4;
      if (opaque && rgba[i + 3] !== 255) throw new Error(`투명한 화소가 있어요 (${x}, ${y})`);
      for (let k = 0; k < bpp; k++) raw[y * (size * bpp + 1) + 1 + x * bpp + k] = rgba[i + k];
    }
  }
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(size, 0);
  ihdr.writeUInt32BE(size, 4);
  ihdr[8] = 8;
  ihdr[9] = opaque ? 2 : 6;
  return Buffer.concat([
    Buffer.from("89504e470d0a1a0a", "hex"),
    chunk("IHDR", ihdr),
    chunk("IDAT", deflateSync(raw, { level: 9 })),
    chunk("IEND", Buffer.alloc(0)),
  ]);
}

const browser = await chromium.launch();
try {
  const tab = await browser.newPage();
  for (const { file, size, kind } of FILES) {
    const { opaque } = KINDS[kind];
    // SVG를 캔버스에 그려 화소를 받는다(스크린샷은 기기 배율·색 프로필에 따라 달라질 수 있다)
    const pixels = await tab.evaluate(
      async ({ markup, size }) => {
        const img = new Image();
        img.src = `data:image/svg+xml;base64,${btoa(markup)}`;
        await img.decode();
        const canvas = document.createElement("canvas");
        canvas.width = size;
        canvas.height = size;
        const ctx = canvas.getContext("2d", { colorSpace: "srgb" });
        ctx.drawImage(img, 0, 0, size, size);
        return Array.from(ctx.getImageData(0, 0, size, size).data);
      },
      { markup: svg(size, KINDS[kind]), size },
    );
    writeFileSync(
      join(root, "public/icons", file),
      encodePng(size, Uint8Array.from(pixels), opaque),
    );
    console.log(`public/icons/${file}`);
  }
} finally {
  await browser.close();
}
