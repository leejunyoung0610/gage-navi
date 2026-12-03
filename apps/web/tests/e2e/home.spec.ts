import { expect, test } from "@playwright/test";

test("홈이 열리고 색인이 꺼져 있어요", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: /계약하기 전에/ })).toBeVisible();
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", /noindex/);
});

test("홈의 데이터 규모는 API 응답에서 그려요 (docs/40 §4.1, T-107)", async ({ page }) => {
  await page.goto("/");
  await page.getByText("자세히 보기").click();
  const scale = page.getByRole("region", { name: "데이터 규모" });
  // 목 API의 가상 값
  await expect(scale).toContainText("98,765건");
  await expect(scale).toContainText("4,321곳");
  await expect(scale).toContainText("2026년 10월 7일 기준");
});

test("예시 자리 보기를 누르면 그 층 페이지로 가요 (T-107)", async ({ page }) => {
  await page.goto("/");
  // 모바일에서는 시트를 펼친 뒤에 보인다 (docs/40 §4.1, T-121)
  await page.getByText("자세히 보기").click();
  await page.getByRole("link", { name: /예시 자리 보기/ }).click();
  await expect(page).toHaveURL(/\/place\/1144012000102470022\/1$/);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
});

test("공유 미리보기 이미지와 파비콘 (docs/40 §12)", async ({ page, request }) => {
  await page.goto("/");
  const og = await page.locator('meta[property="og:image"]').getAttribute("content");
  expect(og).toMatch(/\/og\/home\.png$/);
  expect((await request.get("/og/home.png")).status()).toBe(200);
  expect((await request.get("/og/floor.png")).status()).toBe(200);
  const icon = await page.locator('link[rel="icon"]').first().getAttribute("href");
  expect(icon).toBeTruthy();
  expect((await request.get(icon!)).status()).toBe(200);

  await page.goto("/place/1121510700100470001/1");
  const floorOg = await page.locator('meta[property="og:image"]').getAttribute("content");
  expect(floorOg).toMatch(/\/og\/floor\.png$/);
});

test("색인이 꺼져 있으면 robots.txt가 전체를 막고 사이트맵이 없어요", async ({ request }) => {
  const robots = await request.get("/robots.txt");
  expect(robots.status()).toBe(200);
  const body = await robots.text();
  expect(body).toMatch(/Disallow: \/\s*$/m);
  expect(body).not.toContain("Sitemap:");
  expect((await request.get("/sitemap.xml")).status()).toBe(404);
  expect((await request.get("/sitemaps/11215-1.xml")).status()).toBe(404);
});

test("360px에서 홈에 가로 스크롤이 없어요 (docs/40 §1)", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto("/");
  const { scrollWidth, clientWidth } = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));
  expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
});
