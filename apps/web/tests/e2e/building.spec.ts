/**
 * 건물 단면 — 필지 페이지 층 목록 (docs/40 §13.2, T-133 수용 기준).
 *
 * - 360px·1280px 스크린샷, 가로 스크롤 없음
 * - 키보드로 층마다 이동(Tab 순서 = 위층부터), 보이는 포커스, 목록 구조와 링크 이름(화면 읽기 프로그램)
 * - 주소 검색 결과에서 층 연대기까지 누름 수(2번 이하 — docs/40 §13.1 기준선)
 *
 * API는 tests/e2e/mock-api.mjs(가상 예시)이고, 카카오 지도 SDK는 막는다(외부 호출 없음).
 */
import { expect, test, type Page } from "@playwright/test";

const PNU = "1121510700100470001"; // mock-api.mjs와 같은 가상 예시
const TALL_PNU = "1121510700100470002";
const ROAD_ADDR = "가상특별시 가상구 아주아주긴가상도로이름로 123번길 45";
// 위층부터: 4층 · (3층 기록 없음) · 2층 · 1층 · 지하 1층
const FLOOR_LINKS = ["4", "2", "1", "B1"];

test.beforeEach(async ({ page }) => {
  await page.route("**/dapi.kakao.com/**", (route) => route.abort());
});

async function expectNoHorizontalScroll(page: Page) {
  const { scrollWidth, clientWidth } = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));
  expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
}

/** 단면 안의 모든 요소가 화면 폭 안에 있다(잘림·넘침 없음) */
async function expectSectionInsideViewport(page: Page) {
  const width = page.viewportSize()!.width;
  const overflow = await page
    .getByTestId("building-section")
    .evaluate(
      (ol, w) =>
        [...ol.querySelectorAll("*")]
          .map((el) => el.getBoundingClientRect())
          .filter((r) => r.width > 0 && (r.left < 0 || r.right > w)).length,
      width,
    );
  expect(overflow).toBe(0);
}

const section = (page: Page) => page.getByRole("list", { name: "층 목록(위층부터)" });

for (const viewport of [
  { width: 360, height: 780 },
  { width: 1280, height: 900 },
]) {
  test.describe(`필지 페이지 ${viewport.width}px`, () => {
    test.use({
      viewport,
      isMobile: viewport.width < 1024,
      hasTouch: viewport.width < 1024,
    });

    test("건물 단면 — 위층부터 지하까지, 가로 스크롤 없음, 스크린샷", async ({
      page,
    }, testInfo) => {
      await page.goto(`/place/${PNU}`);
      const list = section(page);
      await expect(list).toBeVisible();
      await expect(page.getByRole("heading", { level: 2, name: "층별 가게 이력" })).toBeVisible();
      await expect(list.getByRole("listitem")).toHaveCount(5);
      const hrefs = await list
        .getByRole("link")
        .evaluateAll((links) => links.map((a) => a.getAttribute("href")));
      expect(hrefs).toEqual(FLOOR_LINKS.map((f) => `/place/${PNU}/${f}`));
      await expect(list.getByRole("listitem").nth(1)).toHaveText("3층 기록 없음");
      await expect(page.getByTestId("ground-line")).toBeVisible();
      // 줄마다 터치 영역 44px 이상
      for (const box of await list
        .getByRole("link")
        .evaluateAll((links) => links.map((a) => a.getBoundingClientRect().height))) {
        expect(box).toBeGreaterThanOrEqual(44);
      }
      await expectNoHorizontalScroll(page);
      await expectSectionInsideViewport(page);
      await page.screenshot({
        path: testInfo.outputPath(`building-${viewport.width}.png`),
        fullPage: true,
      });
      await list.screenshot({ path: testInfo.outputPath(`building-${viewport.width}-list.png`) });
    });

    test("층이 많은 건물 — 기록이 있는 층만, 생략 안내, 가로 스크롤 없음", async ({
      page,
    }, testInfo) => {
      await page.goto(`/place/${TALL_PNU}`);
      const list = section(page);
      await expect(list.getByRole("link")).toHaveCount(8);
      await expect(list.getByText("기록 없음", { exact: true })).toHaveCount(0);
      await expect(page.getByText("기록이 없는 층은 생략했어요.")).toBeVisible();
      await expect(list.getByRole("link").first()).toContainText("옥탑");
      await expectNoHorizontalScroll(page);
      await expectSectionInsideViewport(page);
      await page.screenshot({
        path: testInfo.outputPath(`building-tall-${viewport.width}.png`),
        fullPage: true,
      });
    });
  });
}

test.describe("키보드·화면 읽기 프로그램 (1280px)", () => {
  test.use({ viewport: { width: 1280, height: 900 }, isMobile: false, hasTouch: false });

  test("목록 구조와 링크 이름에 층 이름·지금 영업 중·기록 수가 글자로 있다", async ({ page }) => {
    await page.goto(`/place/${PNU}`);
    // 넓은 화면은 기록 수·폐업 연도가 오른쪽 열에 두 줄이라 사이의 "·"가 없다
    await expect(section(page)).toMatchAriaSnapshot(`
      - list "층 목록(위층부터)":
        - listitem:
          - link "4층 지금 영업 중 기록 없음 기록 2건 최근 폐업 2008년"
        - listitem:
          - paragraph: 3층 기록 없음
        - listitem:
          - link "2층 지금 영업 중 100곳 일반음식점 기록 2,370건 최근 폐업 2026년"
        - listitem:
          - link "1층 지금 영업 중 8곳 일반음식점, 휴게음식점, 제과점 기록 30건 최근 폐업 2025년"
        - listitem:
          - link "지하 1층 지금 영업 중 1곳 휴게음식점 기록 3건 최근 폐업 2019년"
    `);
  });

  test("Tab으로 위층부터 층마다 옮겨 가고, 포커스가 보인다", async ({ page }) => {
    await page.goto(`/place/${PNU}`);
    const first = section(page).getByRole("link").first();
    // 페이지 처음부터 Tab만으로 단면의 첫 층에 닿는다
    for (let i = 0; i < 30 && !(await first.evaluate((el) => el === document.activeElement)); i++) {
      await page.keyboard.press("Tab");
    }
    await expect(first).toBeFocused();
    const visited: string[] = [];
    for (const floor of FLOOR_LINKS) {
      const focused = page.locator(":focus");
      await expect(focused).toHaveAttribute("href", `/place/${PNU}/${floor}`);
      // 보이는 포커스: globals.css의 :focus-visible 3px 테두리
      const outline = await focused.evaluate((el) => {
        const style = getComputedStyle(el);
        return { style: style.outlineStyle, width: style.outlineWidth };
      });
      expect(outline).toEqual({ style: "solid", width: "3px" });
      visited.push(floor);
      await page.keyboard.press("Tab");
    }
    expect(visited).toEqual(FLOOR_LINKS);
    // 마지막 층 다음은 단면 밖
    expect(
      await page.evaluate(() => document.activeElement?.closest("ol")?.getAttribute("aria-label")),
    ).not.toBe("층 목록(위층부터)");
    // Enter로 그 층 페이지에 간다
    await page.keyboard.press("Shift+Tab");
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(new RegExp(`/place/${PNU}/B1$`));
  });
});

test("주소 검색 결과에서 층 연대기까지 2번 누른다 (모바일 390px)", async ({ page }) => {
  expect(page.viewportSize()).toEqual({ width: 390, height: 844 });
  let taps = 0;
  const tap = async (locator: ReturnType<Page["locator"]>) => {
    taps += 1;
    await locator.tap();
  };

  await page.goto("/");
  await page.getByLabel("주소", { exact: true }).fill("가상도로이름로 123");
  const results = page.getByRole("list", { name: "주소 결과" });
  const result = results.getByRole("button", { name: new RegExp(ROAD_ADDR) });
  await expect(result).toBeVisible();

  // 누름 1: 검색 결과 → 필지(건물 단면)
  await tap(result);
  await expect(page).toHaveURL(new RegExp(`/place/${PNU}$`));
  const floor = section(page).getByRole("link", { name: /^1층/ });
  // 스크롤 없이 첫 화면에 층 줄이 보인다(아래 탭 막대 4rem 위)
  const box = await floor.boundingBox();
  expect(box!.y + box!.height).toBeLessThanOrEqual(844 - 64);

  // 누름 2: 층 줄 → 층 연대기
  await tap(floor);
  await expect(page).toHaveURL(new RegExp(`/place/${PNU}/1$`));
  await expect(page.getByTestId("floor-chronicle")).toBeVisible();
  expect(taps).toBeLessThanOrEqual(2);
  expect(taps).toBe(2);
});
