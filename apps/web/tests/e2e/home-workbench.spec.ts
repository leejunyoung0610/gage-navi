import { expect, test, type Page } from "@playwright/test";

/**
 * 환경별 홈 (docs/40 §3·§4.1, T-121 수용 기준). 값은 가상 API(tests/e2e/mock-api.mjs)의 가상 예시다
 */

const PNU = "1121510700100470001"; // 가상 예시 (mock-api.mjs)

async function noHorizontalScroll(page: Page) {
  const { scrollWidth, clientWidth } = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));
  expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
}

test.describe("390px", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("시트 접힘에 핵심 숫자 4개, 자세히 보기로 펼쳐요 · 가로 스크롤 없음", async ({ page }) => {
    await page.goto("/");
    const sheet = page.getByRole("region", { name: "서울 전체", exact: true });
    await expect(sheet).toBeVisible();
    // 접힘: 핵심 숫자 4개 (가상 값)
    await expect(sheet).toContainText("3년 내 폐업률");
    await expect(sheet).toContainText("35.1% (95% 신뢰구간 34.9~35.3%)");
    await expect(sheet).toContainText("지금 영업 중");
    await expect(sheet).toContainText("2026년 9월 개업·폐업(신고 기준)");
    await expect(sheet).toContainText("폐업 처리 몰린 날 2곳 제외");
    await expect(sheet).toContainText("기록 수");
    await expect(sheet).toContainText("2026년 10월 7일 데이터 기준");
    await expect(sheet).not.toContainText("지난달");
    const detail = sheet.getByRole("heading", { name: "층 규모별 3년 내 폐업률" });
    await expect(detail).toBeHidden();
    await noHorizontalScroll(page);

    // 펼침
    await sheet.getByText("자세히 보기").click();
    await expect(detail).toBeVisible();
    await expect(sheet).toContainText("검증 기준을 통과하지 못해 보여 주지 않아요");
    await expect(sheet.getByRole("link", { name: /예시 자리 보기/ })).toBeVisible();
    await noHorizontalScroll(page);
  });

  test("지도 가까이 범례와 한계 한 줄, 칸은 구간 이름과 비율", async ({ page }) => {
    await page.goto("/");
    await expect(
      page.getByText("신뢰구간 기준, 표본이 커서 작은 차이도 구별될 수 있어요"),
    ).toBeVisible();
    await expect(
      page.getByText(
        "업종이나 층 구성 차이를 맞추지 않은 단순 비율이라, 구 자체의 영향으로 볼 수는 없어요.",
      ),
    ).toBeVisible();
    const map = page.getByRole("list", { name: /서울 구 지도/ });
    await expect(map.getByRole("link")).toHaveCount(25);
    await expect(
      map.getByRole("link", { name: "광진구, 3년 내 폐업률 표본이 적어요" }),
    ).toBeVisible();
    await expect(
      map.getByRole("link", { name: /^도봉구, 3년 내 폐업률 34\.0%, 서울보다 낮음$/ }),
    ).toBeVisible();
  });

  test("구를 고르면 그 구의 값, 표시값이 서울과 같게 보이면 반올림 각주", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("link", { name: /^도봉구,/ }).click();
    await expect(page).toHaveURL(/\/\?gu=11320$/);
    const sheet = page.getByRole("region", { name: "도봉구", exact: true });
    await expect(sheet).toContainText("서울보다 낮음");
    await expect(sheet).toContainText("반올림 전 값으로 비교했어요");
    await page.getByRole("link", { name: "서울 전체 보기" }).click();
    await expect(page).toHaveURL(/\/$/);
  });

  for (const path of ["/", `/place/${PNU}`, `/place/${PNU}/1`, "/methodology"]) {
    test(`하단 탭 3개가 보여요: ${path}`, async ({ page }) => {
      await page.goto(path);
      const bar = page.getByRole("navigation", { name: "하단 탭" });
      await expect(bar).toBeVisible();
      await expect(bar.getByRole("link")).toHaveText(["지도", "주소 찾기", "데이터와 방법"]);
      await expect(page.getByRole("navigation", { name: "주 메뉴" })).toBeHidden();
    });
  }
});

test.describe("1280px", () => {
  test.use({ viewport: { width: 1280, height: 800 } });

  test("작업대: 왼쪽 지도·오른쪽 상세, 지도/표 전환", async ({ page }) => {
    await page.goto("/");
    const map = page.getByRole("list", { name: /서울 구 지도/ });
    const panel = page.getByRole("region", { name: "서울 전체", exact: true });
    await expect(map).toBeVisible();
    await expect(panel).toBeVisible();
    const [mapBox, panelBox] = [await map.boundingBox(), await panel.boundingBox()];
    expect(mapBox!.x + mapBox!.width).toBeLessThanOrEqual(panelBox!.x);
    // 시트는 없다
    await expect(page.getByText("자세히 보기")).toBeHidden();

    await page.getByRole("link", { name: "표로 보기" }).click();
    await expect(page).toHaveURL(/view=table/);
    const table = page.getByRole("table");
    await expect(table).toBeVisible();
    await expect(table.getByRole("row")).toHaveCount(27); // 머리 줄 + 서울 + 25개 구
    await expect(map).toHaveCount(0);

    await page.getByRole("link", { name: "폐업률", exact: true }).click();
    await expect(page).toHaveURL(/tab=area/);
    await expect(page).toHaveURL(/view=table/);
    await expect(panel.getByRole("heading", { name: "서울 전체의 3년 내 폐업률" })).toBeVisible();
    await noHorizontalScroll(page);
  });

  test("하단 탭이 없고 헤더 메뉴가 있어요", async ({ page }) => {
    for (const path of ["/", `/place/${PNU}/1`, "/methodology"]) {
      await page.goto(path);
      await expect(page.getByRole("navigation", { name: "하단 탭" })).toBeHidden();
      await expect(page.getByRole("navigation", { name: "주 메뉴" })).toBeVisible();
    }
  });
});

test.describe("JS 없이", () => {
  test.use({ javaScriptEnabled: false, viewport: { width: 390, height: 844 } });

  test("구를 고를 수 있어요 — 링크로 URL이 바뀌고 서버가 그 구를 그려요", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("link", { name: /^마포구,/ }).click();
    await expect(page).toHaveURL(/\/\?gu=11440$/);
    await expect(page.getByRole("region", { name: "마포구", exact: true })).toBeVisible();
    // 시트 펼침도 JS 없이 (<details>)
    await page.getByText("자세히 보기").click();
    await expect(
      page.getByRole("heading", { name: "마포구의 3년 내 폐업률" }).first(),
    ).toBeVisible();
  });
});

test("잘못된 URL 값은 서울 전체로 보여 줘요", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const response = await page.goto("/?gu=99999&tab=nope&view=globe");
  expect(response!.status()).toBe(200);
  await expect(page.getByRole("region", { name: "서울 전체", exact: true })).toBeVisible();
  await expect(page.getByRole("list", { name: /서울 구 지도/ })).toBeVisible();
});
