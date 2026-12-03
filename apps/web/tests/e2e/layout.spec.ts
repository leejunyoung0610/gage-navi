import { expect, test } from "@playwright/test";

test("헤더 메뉴와 푸터 안내가 있어요 (docs/40 §3)", async ({ page }) => {
  // 헤더 메뉴는 1024px 이상에서만 보인다 — 모바일은 하단 탭(T-121)
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/");
  const menu = page.getByRole("navigation", { name: "주 메뉴" });
  await expect(menu.getByRole("link")).toHaveText(["자리 이력", "데이터와 방법"]);
  // 보류 모듈(ADR-030)로 가는 링크가 화면 어디에도 없다 (T-107)
  for (const href of ["/funding", "/closure", "/profile"]) {
    await expect(page.locator(`a[href^="${href}"]`)).toHaveCount(0);
  }
  const footer = page.getByRole("contentinfo");
  await expect(footer).toContainText("행정안전부 인허가 데이터");
  await expect(footer).toContainText("가게내비는 신청을 대행하거나 수수료를 받지 않아요.");
  await expect(footer.getByRole("link", { name: "데이터와 계산 방법 보기" })).toHaveAttribute(
    "href",
    "/methodology",
  );
});

test("본문 글자 17px, 줄 간격 1.6 (docs/40 §1)", async ({ page }) => {
  await page.goto("/");
  const style = await page.evaluate(() => {
    const s = getComputedStyle(document.body);
    return { fontSize: s.fontSize, lineHeight: s.lineHeight };
  });
  expect(style.fontSize).toBe("17px");
  expect(parseFloat(style.lineHeight)).toBeCloseTo(17 * 1.6, 1);
});
