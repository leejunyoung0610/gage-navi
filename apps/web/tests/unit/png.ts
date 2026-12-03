/**
 * 테스트용 PNG 읽기 (T-117). 8비트 RGB·RGBA, 비월(non-interlaced)만 — scripts/make-icons.mjs와
 * Chromium 스크린샷(make-og.mjs)이 만드는 형식. 다른 형식이면 에러를 낸다.
 */
import { readFileSync } from "node:fs";
import { inflateSync } from "node:zlib";

export type Png = {
  width: number;
  height: number;
  /** 2 = RGB(투명도 없음), 6 = RGBA */
  colorType: number;
  /** 화소 [r, g, b, a] (RGB면 a = 255) */
  pixel(x: number, y: number): [number, number, number, number];
};

export function readPng(path: string): Png {
  const buf = readFileSync(path);
  if (buf.subarray(0, 8).toString("hex") !== "89504e470d0a1a0a")
    throw new Error(`PNG 아님: ${path}`);
  let off = 8;
  let width = 0;
  let height = 0;
  let colorType = 0;
  const idat: Buffer[] = [];
  while (off < buf.length) {
    const len = buf.readUInt32BE(off);
    const type = buf.toString("ascii", off + 4, off + 8);
    const data = buf.subarray(off + 8, off + 8 + len);
    if (type === "IHDR") {
      width = data.readUInt32BE(0);
      height = data.readUInt32BE(4);
      const depth = data[8];
      colorType = data[9] ?? 0;
      if (depth !== 8 || (colorType !== 2 && colorType !== 6) || data[12] !== 0) {
        throw new Error(`지원하지 않는 PNG 형식: ${path}`);
      }
    } else if (type === "IDAT") idat.push(data);
    off += 12 + len;
  }
  const bpp = colorType === 6 ? 4 : 3;
  const stride = width * bpp;
  const raw = inflateSync(Buffer.concat(idat));
  const out = Buffer.alloc(stride * height);
  for (let y = 0; y < height; y++) {
    const filter = raw[y * (stride + 1)];
    for (let i = 0; i < stride; i++) {
      const x = raw[y * (stride + 1) + 1 + i] ?? 0;
      const a = i >= bpp ? (out[y * stride + i - bpp] ?? 0) : 0;
      const b = y > 0 ? (out[(y - 1) * stride + i] ?? 0) : 0;
      const c = i >= bpp && y > 0 ? (out[(y - 1) * stride + i - bpp] ?? 0) : 0;
      let v: number;
      if (filter === 0) v = x;
      else if (filter === 1) v = x + a;
      else if (filter === 2) v = x + b;
      else if (filter === 3) v = x + ((a + b) >> 1);
      else if (filter === 4) {
        const p = a + b - c;
        const pa = Math.abs(p - a);
        const pb = Math.abs(p - b);
        const pc = Math.abs(p - c);
        v = x + (pa <= pb && pa <= pc ? a : pb <= pc ? b : c);
      } else throw new Error(`알 수 없는 필터 ${filter}: ${path}`);
      out[y * stride + i] = v & 0xff;
    }
  }
  return {
    width,
    height,
    colorType,
    pixel(x, y) {
      const i = y * stride + x * bpp;
      return [out[i] ?? 0, out[i + 1] ?? 0, out[i + 2] ?? 0, bpp === 4 ? (out[i + 3] ?? 0) : 255];
    },
  };
}
