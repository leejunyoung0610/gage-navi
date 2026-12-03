// 정적 OG 이미지 2장(1200×630)을 만든다 (docs/40 §12, T-107·T-108). `node scripts/make-og.mjs`
//
// 내용: 앱 아이콘 + "가게내비" + 한 줄 소개(2026-12-02 사용자 결정). 상호·주소·숫자는 넣지 않는다.
// 막대(장식 띠)는 넣지 않는다 — 실제 데이터가 아닌 막대는 데이터로 오해받는다.
// 글꼴: Pretendard 1.3.9 Bold, SIL OFL 1.1 (scripts/fonts/Pretendard-LICENSE.txt,
// https://github.com/orioncactus/pretendard). 이미지를 만들 때만 쓰고 웹 화면에는 싣지 않는다.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "@playwright/test";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const icon = readFileSync(join(root, "public/icons/icon-512.png")).toString("base64");
const font = readFileSync(join(root, "scripts/fonts/Pretendard-Bold.woff2")).toString("base64");

const COLOR = { brand: "#0b3d2e", ink: "#13251d" }; // lib/tokens.ts의 brand·ink (ADR-032)

const IMAGES = {
  home: "계약하기 전에, 그 자리를 거쳐 간 가게들",
  floor: "이 층의 가게 이력",
};

function page(tagline) {
  return `<!doctype html><html><head><meta charset="utf-8"><style>
@font-face { font-family: "OG"; src: url(data:font/woff2;base64,${font}) format("woff2"); font-weight: 700; }
body { margin: 0; font-family: "OG"; font-weight: 700; word-break: keep-all; }
</style></head><body>
<div style="position:relative;width:1200px;height:630px;background:#fff;overflow:hidden">
  <div style="position:absolute;left:104px;right:96px;top:0;bottom:0;display:flex;flex-direction:column;justify-content:center">
    <div style="display:flex;align-items:center;gap:40px">
      <img src="data:image/png;base64,${icon}" width="152" height="152" style="border-radius:34px">
      <div style="font-size:112px;line-height:1;color:${COLOR.ink};letter-spacing:-2px">가게내비</div>
    </div>
    <div style="margin-top:56px;font-size:60px;line-height:1.3;color:${COLOR.brand};letter-spacing:-1px">${tagline}</div>
  </div>
</div></body></html>`;
}

const browser = await chromium.launch();
try {
  const tab = await browser.newPage({ viewport: { width: 1200, height: 630 } });
  for (const [name, tagline] of Object.entries(IMAGES)) {
    await tab.setContent(page(tagline));
    await tab.evaluate(() => document.fonts.ready);
    // 글꼴이 실제로 쓰였는지 확인한다(시스템 글꼴로 대신 그려지면 만드는 컴퓨터마다 결과가 달라진다)
    const loaded = await tab.evaluate(() => document.fonts.check('700 60px "OG"', "가게내비"));
    if (!loaded) throw new Error("Pretendard 글꼴을 불러오지 못했어요");
    await tab.screenshot({ path: join(root, `public/og/${name}.png`) });
    console.log(`public/og/${name}.png`);
  }
} finally {
  await browser.close();
}
