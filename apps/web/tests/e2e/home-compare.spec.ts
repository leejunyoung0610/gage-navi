import { expect, test, type Locator, type Page } from "@playwright/test";

/**
 * 데스크톱 미리보기·비교 (docs/40 §4.1 "T-125에서 정한 것", T-125 수용 기준).
 * 값은 가상 API(tests/e2e/mock-api.mjs)의 가상 예시다. 구 코드: 종로구 11110 · 중구 11140 · 용산구 11170 ·
 * 성동구 11200 · 서대문구 11410 · 마포구 11440
 */

const SHORTCUT = process.platform === "darwin" ? "Meta+K" : "Control+K";

/** Tab만 눌러 조건에 맞는 요소까지 간다(키보드만) */
async function tabTo(page: Page, target: Locator, limit = 80) {
  for (let i = 0; i < limit; i++) {
    await page.keyboard.press("Tab");
    if (await target.evaluate((el) => el === document.activeElement).catch(() => false)) return;
  }
  throw new Error("Tab으로 닿지 못했어요");
}

function pinList(page: Page) {
  return page.getByRole("region", { name: "담은 구 나란히 보기" }).locator("visible=true");
}

test.describe("1280px 마우스·키보드 (hover: hover, pointer: fine)", () => {
  test.use({ viewport: { width: 1280, height: 800 }, isMobile: false, hasTouch: false });

  test("키보드만으로 검색·이동·담기·빼기", async ({ page }) => {
    await page.goto("/");
    const search = page.getByRole("searchbox", { name: "주소" });
    await expect(search).toHaveAttribute("aria-keyshortcuts", /\+K$/);
    await expect(page.getByText(/^(Ctrl\+K|⌘K)로 바로 찾기$/)).toBeVisible();

    // 단축키: Ctrl+K(⌘K) → 검색창. 한 글자 "/"는 아무것도 하지 않는다
    await page.keyboard.press("/");
    await expect(search).not.toBeFocused();
    await page.keyboard.press(SHORTCUT);
    await expect(search).toBeFocused();
    await search.blur();

    // 지도: Tab 한 번으로 들어가고(로빙 tabindex), 화살표로 칸을 옮긴다
    const map = page.getByRole("list", { name: /서울 구 지도/ });
    const jongno = map.getByRole("link", { name: /^종로구,/ });
    await tabTo(page, jongno);
    await expect(page.getByRole("tooltip")).toContainText("종로구");
    await expect(page.getByRole("tooltip")).toContainText("95% 신뢰구간");
    await page.keyboard.press("ArrowLeft");
    const seodaemun = map.getByRole("link", { name: /^서대문구,/ });
    await expect(seodaemun).toBeFocused();
    await expect(map.locator('a[tabindex="0"]')).toHaveCount(1);
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/\?gu=11410$/);

    // 담기
    const add = page.getByRole("link", { name: "서대문구 비교에 담기" });
    await tabTo(page, add);
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/\?gu=11410&pin=11410$/);

    // 다른 구를 지도에서 골라 하나 더 담는다
    const mapo = map.getByRole("link", { name: /^마포구,/ });
    await tabTo(page, map.locator('a[tabindex="0"]'));
    await page.keyboard.press("ArrowDown"); // 서대문구 [2,1] → 중구 [2,2]
    await page.keyboard.press("ArrowLeft"); // → 마포구 [1,2]
    await expect(mapo).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/\?gu=11440&pin=11410$/);
    await tabTo(page, page.getByRole("link", { name: "마포구 비교에 담기" }));
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/\?gu=11440&pin=11410&pin=11440$/);
    await expect(pinList(page).getByRole("listitem")).toHaveText([/^서대문구/, /^마포구/]);

    // 빼기 (나란히 보기의 빼기 링크)
    await tabTo(page, pinList(page).getByRole("link", { name: "서대문구 비교에서 빼기" }));
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/\?gu=11440&pin=11440$/);
    await expect(pinList(page).getByRole("listitem")).toHaveText([/^마포구/]);
  });

  test("올리면 그 구의 값 미리보기", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("link", { name: /^도봉구,/ }).hover();
    const tip = page.getByRole("tooltip");
    await expect(tip).toBeVisible();
    await expect(tip).toContainText("도봉구");
    await expect(tip).toContainText("3년 내 폐업률 34.0% (95% 신뢰구간 32.9~35.1%)");
    await expect(tip).toContainText("서울보다 낮음");
  });

  test("pin URL은 담은 순서 그대로, 잘못된 값은 무시, 4곳째는 이유를 보여 줘요", async ({
    page,
  }) => {
    let dialog = false;
    page.on("dialog", () => (dialog = true));
    await page.goto("/?gu=11200&pin=11170&pin=99999&pin=11110&pin=11170&pin=11140");
    await expect(pinList(page).getByRole("listitem")).toHaveText([/^용산구/, /^종로구/, /^중구/]);
    await expect(pinList(page)).toContainText(
      "담은 순서대로 보여요. 신뢰구간이 겹치면 차이가 없을 수도 있어요.",
    );
    await expect(page.getByRole("link", { name: /비교에 담기$/ })).toHaveCount(0);
    await expect(
      page
        .getByText("비교는 3곳까지 담을 수 있어요. 하나를 빼면 담을 수 있어요.")
        .locator("visible=true"),
    ).toBeVisible();
    expect(dialog).toBe(false);
  });
});

test.describe("터치 기기 (pointer: coarse)", () => {
  test.use({ viewport: { width: 390, height: 844 } }); // 기본 프로젝트: isMobile·hasTouch

  test("미리보기 조각이 붙지 않아요 — 칸 링크는 그대로", async ({ page }) => {
    await page.goto("/");
    await page.waitForLoadState("networkidle");
    await expect(page.getByRole("tooltip")).toHaveCount(0);
    await expect(page.locator("[data-region-map] a[tabindex]")).toHaveCount(0);
    await expect(page.getByRole("searchbox", { name: "주소" })).not.toHaveAttribute(
      "aria-keyshortcuts",
    );
  });

  test("pin이 든 링크를 열면 시트(접힘)에 비교 목록이 보여요", async ({ page }) => {
    await page.goto("/?pin=11440&pin=11110");
    const sheet = page.locator("section[aria-labelledby='sheet-title']");
    const list = sheet.getByRole("region", { name: "담은 구 나란히 보기" });
    await expect(list).toBeVisible();
    await expect(list.getByRole("listitem")).toHaveText([/^마포구.*%/, /^종로구.*%/]);
    await expect(sheet.getByText("자세히 보기")).toBeVisible(); // 접힘 상태 그대로
  });
});

test.describe("360px 터치 기기 (결정 8)", () => {
  test.use({ viewport: { width: 360, height: 740 } });

  test("시트에서 담기·빼기, 3곳을 담아도 시트가 넘치지 않아요(스크린샷)", async ({
    page,
  }, testInfo) => {
    await page.goto("/?gu=11440");
    const sheet = page.locator("section[aria-labelledby='sheet-title']");
    // 시트에서 담기
    await sheet.getByRole("link", { name: "마포구 비교에 담기" }).click();
    await expect(page).toHaveURL(/\/\?gu=11440&pin=11440$/);

    // 3곳을 담고, 담지 않은 구를 고른 상태(안내 문구까지 나오는 가장 긴 접힘)
    await page.goto("/?gu=11200&pin=11440&pin=11110&pin=11140");
    const list = sheet.getByRole("region", { name: "담은 구 나란히 보기" });
    await expect(list.getByRole("listitem")).toHaveCount(3);
    await expect(sheet.getByText(/^비교는 3곳까지 담을 수 있어요/)).toBeVisible();

    const viewport = page.viewportSize()!;
    const box = (await sheet.boundingBox())!;
    const bar = (await page.getByRole("navigation", { name: "하단 탭" }).boundingBox())!;
    expect(box.height).toBeLessThanOrEqual(viewport.height * 0.75 + 1); // max-h 75dvh
    expect(box.y).toBeGreaterThanOrEqual(0);
    expect(box.y + box.height).toBeLessThanOrEqual(bar.y + 1); // 하단 탭에 가리지 않는다
    const overflowX = await sheet.evaluate((el) => el.scrollWidth - el.clientWidth);
    expect(overflowX).toBeLessThanOrEqual(0);
    const { scrollWidth, clientWidth } = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      clientWidth: document.documentElement.clientWidth,
    }));
    expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
    // 스크린샷은 test-results/(커밋하지 않음)에 남기고 보고서에도 붙인다
    const shot = testInfo.outputPath("360px-3곳-시트.png");
    await page.screenshot({ path: shot });
    await testInfo.attach("360px-3곳-시트", { path: shot, contentType: "image/png" });

    // 시트에서 빼기 — 나머지 순서는 그대로
    await list.getByRole("link", { name: "종로구 비교에서 빼기" }).click();
    await expect(page).toHaveURL(/\/\?gu=11200&pin=11440&pin=11140$/);
  });
});

test.describe("JS 없이", () => {
  test.use({ javaScriptEnabled: false, viewport: { width: 1280, height: 800 } });

  test("담기·빼기가 링크로 돼요", async ({ page }) => {
    await page.goto("/?gu=11440");
    await page.getByRole("link", { name: "마포구 비교에 담기" }).click();
    await expect(page).toHaveURL(/\/\?gu=11440&pin=11440$/);
    await expect(pinList(page).getByRole("listitem")).toHaveText([/^마포구/]);
    await page.getByRole("link", { name: "마포구 비교에서 빼기" }).first().click();
    await expect(page).toHaveURL(/\/\?gu=11440$/);
  });
});
