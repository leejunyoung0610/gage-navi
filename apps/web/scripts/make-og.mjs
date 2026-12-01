// 정적 OG 이미지 2장(1200×630)을 만든다 (docs/40 §12, T-107). `node scripts/make-og.mjs`
//
// 글자·상호·주소·숫자를 넣지 않는다 — 앱 아이콘과 장식 띠뿐이다(한글 글꼴 라이선스 확인을 피한다).
// 띠의 색 의미는 T-108 층 연대기 그림과 같다: 영업 중 / 폐업 / 빈 기간(막대 없는 회색 바탕).
// 띠의 길이는 장식용 고정 비율이고 실제 데이터가 아니다. 데이터처럼 보이지 않게 축·눈금·숫자를 넣지 않는다.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "@playwright/test";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const icon = readFileSync(join(root, "public/icons/icon-512.png")).toString("base64");

const COLOR = { open: "#0f766e", closed: "#8cc5bf", gap: "#e5e5e5", brandStrong: "#115e59" };

/** 한 줄 띠: [종류, 길이 비율]. 빈 기간은 막대 없이 바탕만 */
function strip(segments, top, height) {
  const total = segments.reduce((sum, [, n]) => sum + n, 0);
  let left = 0;
  const bars = segments
    .map(([kind, n]) => {
      const width = (n / total) * 100;
      const bar =
        kind === "gap"
          ? ""
          : `<span style="position:absolute;left:${left}%;width:calc(${width}% - 6px);top:0;bottom:0;border-radius:${height / 2}px;background:${COLOR[kind]}"></span>`;
      left += width;
      return bar;
    })
    .join("");
  return `<div style="position:absolute;left:0;right:0;top:${top}px;height:${height}px;border-radius:${height / 2}px;background:${COLOR.gap}">${bars}</div>`;
}

const IMAGES = {
  // 홈: 띠 한 줄
  home: strip(
    [
      ["closed", 3],
      ["closed", 5],
      ["gap", 2],
      ["closed", 4],
      ["open", 3],
    ],
    0,
    44,
  ),
  // 층 페이지: 업소마다 한 줄인 연대기 모양(겹침·빈 기간이 보이게)
  floor: [
    [
      ["closed", 4],
      ["gap", 11],
    ],
    [
      ["gap", 3],
      ["closed", 5],
      ["gap", 7],
    ],
    [
      ["gap", 9],
      ["closed", 3],
      ["gap", 3],
    ],
    [
      ["gap", 11],
      ["open", 4],
    ],
  ]
    .map((segments, i) => strip(segments, i * 40, 26))
    .join(""),
};

function page(body, height) {
  return `<!doctype html><html><body style="margin:0">
<div style="position:relative;width:1200px;height:630px;background:#fff;overflow:hidden">
  <div style="position:absolute;left:0;top:0;bottom:0;width:28px;background:${COLOR.open}"></div>
  <img src="data:image/png;base64,${icon}" width="168" height="168"
       style="position:absolute;left:116px;top:96px;border-radius:36px">
  <div style="position:absolute;left:116px;right:96px;bottom:${250 - height}px;height:${height}px">${body}</div>
</div></body></html>`;
}

const browser = await chromium.launch();
try {
  const tab = await browser.newPage({ viewport: { width: 1200, height: 630 } });
  for (const [name, body] of Object.entries(IMAGES)) {
    await tab.setContent(page(body, name === "home" ? 44 : 146));
    await tab.screenshot({ path: join(root, `public/og/${name}.png`) });
    console.log(`public/og/${name}.png`);
  }
} finally {
  await browser.close();
}
