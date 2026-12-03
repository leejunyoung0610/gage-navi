import { expect, test, type Page } from "@playwright/test";

/**
 * 업종 구역·층 페이지 업태 줄 (docs/40 §4.1·§4.4, T-119). 값은 가상 API(tests/e2e/mock-api.mjs)의 가상 예시다
 */

const PNU = "1121510700100470001"; // 가상 예시 (mock-api.mjs)

async function noHorizontalScroll(page: Page) {
  const { scrollWidth, clientWidth } = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));
  expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
}

test.describe("1280px 업종 탭", () => {
  test.use({ viewport: { width: 1280, height: 900 } });

  test("칩은 응답 순서 5개 + 더 보기, 고르면 값과 개업연도 범위", async ({ page }) => {
    await page.goto("/?tab=biz");
    const panel = page.getByRole("region", { name: "서울 전체", exact: true }).last();
    const top = panel.getByRole("list", { name: "업종 고르기" }).getByRole("link");
    await expect(top).toHaveText(["가상한식", "가상커피", "가상호프", "가상양식", "가상휴게"]);
    await panel.getByText("업종 4개 더 보기").click();
    await expect(panel.getByRole("list", { name: "업종 더 보기" }).getByRole("link")).toHaveText([
      "기타",
      "기타 가상휴게",
      "나가상옛",
      "다가상긴",
    ]);
    await top.nth(1).click();
    await expect(page).toHaveURL(/tab=biz&biz=/);
    await expect(panel).toContainText("2005~2023년 개업 기준");
    await expect(panel).toContainText("서울 전체 지금 영업 중");
    await expect(panel.getByRole("link", { name: /가상커피/ })).toHaveAttribute(
      "aria-current",
      "true",
    );
  });

  test("'기타 '로 시작하는 업태는 더 보기에 설명과 함께", async ({ page }) => {
    await page.goto(`/?tab=biz&biz=${encodeURIComponent("기타 가상휴게")}`);
    const panel = page.getByRole("region", { name: "서울 전체", exact: true }).last();
    await expect(
      panel.getByRole("list", { name: "업종 고르기" }).getByRole("link", { name: /기타/ }),
    ).toHaveCount(0);
    await expect(panel).toContainText("원천 분류상 기타예요");
  });

  test("구를 고르면 그 구의 영업 중 수, 절반이 닫히지 않은 업종 문구", async ({ page }) => {
    await page.goto(`/?gu=11440&tab=biz&biz=${encodeURIComponent("다가상긴")}`);
    const panel = page.getByRole("region", { name: "마포구", exact: true }).last();
    await expect(panel).toContainText("마포구 지금 영업 중");
    await expect(panel).toContainText("108곳");
    await expect(panel).toContainText("아직 절반이 닫히지 않았어요");
  });
});

test.describe("JS 없이", () => {
  test.use({ javaScriptEnabled: false, viewport: { width: 1280, height: 900 } });

  test("업종 칩 링크로 고를 수 있어요", async ({ page }) => {
    await page.goto("/?tab=biz");
    const panel = page.getByRole("region", { name: "서울 전체", exact: true }).last();
    await panel.getByRole("link", { name: "가상한식" }).click();
    await expect(page).toHaveURL(/biz=/);
    await expect(panel.getByRole("link", { name: /가상한식/ })).toHaveAttribute(
      "aria-current",
      "true",
    );
  });
});

test.describe("390px 시트", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("펼침에 업종 구역, 가로 스크롤 없음", async ({ page }) => {
    await page.goto(`/?biz=${encodeURIComponent("가상호프")}`);
    const sheet = page.getByRole("region", { name: "서울 전체", exact: true }).first();
    await sheet.getByText("자세히 보기").click();
    await expect(sheet.getByRole("heading", { name: "업종", exact: true })).toBeVisible();
    await expect(sheet).toContainText("2005~2026년 개업 기준");
    await noHorizontalScroll(page);
  });
});

test.describe("층 페이지 360px", () => {
  test.use({ viewport: { width: 360, height: 740 } });

  test("업태별 기록 줄 — 사실만", async ({ page }) => {
    await page.goto(`/place/${PNU}/1`);
    const section = page.getByRole("region", { name: "업태별 기록" });
    await expect(section).toContainText("이 층의 분식 기록 20건: 영업 중 6, 폐업 14");
    await noHorizontalScroll(page);
  });
});
