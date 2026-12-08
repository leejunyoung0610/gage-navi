/**
 * 필지·층 이력 페이지 (docs/40 §4.3·4.4, T-033 수용 기준 "360px에서 가로 스크롤 없음").
 * API는 tests/e2e/mock-api.mjs(가상 예시)다. 카카오 지도 SDK는 막는다(외부 호출 없음).
 */
import { expect, test, type Page } from "@playwright/test";

const PNU = "1121510700100470001"; // mock-api.mjs와 같은 가상 예시

test.use({ viewport: { width: 360, height: 780 } });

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

test("필지 페이지 360px — 층 목록·층 미상 기록·전체 보기에서 가로 스크롤 없음", async ({
  page,
}) => {
  await page.goto(`/place/${PNU}`);
  await expect(page.getByRole("heading", { name: "층을 알 수 없는 기록 25건" })).toBeVisible();
  await expect(page.getByRole("link", { name: /지하 1층/ })).toBeVisible();
  await expect(
    page.getByRole("link", { name: "가상특별시 가상구 아주긴이름의가상동 4-3" }),
  ).toBeVisible();
  await expectNoHorizontalScroll(page);
  await page.getByRole("button", { name: "전체 보기(25건)" }).click();
  await expectNoHorizontalScroll(page);
});

test("층 페이지 360px — 기준율 표시, 타임라인 전체 보기, 정정 시트에서 가로 스크롤 없음", async ({
  page,
}) => {
  await page.goto(`/place/${PNU}/1`);
  await expect(page).toHaveTitle(/1층 가게 이력 \| 가게내비/);
  await expect(page.getByRole("region", { name: "비슷한 자리의 3년 내 폐업률" })).toContainText(
    "43.1%",
  );
  await expectNoHorizontalScroll(page);
  await page.getByRole("button", { name: "전체 보기(30건)" }).click();
  await expectNoHorizontalScroll(page);
  await page.getByRole("button", { name: "정보가 잘못됐나요?" }).click();
  await expect(page.getByRole("dialog", { name: "정보 정정 요청" })).toBeVisible();
  await expectNoHorizontalScroll(page);
});

test("층 페이지 첫 면 — 층 이름이 제목, 요약은 칩이 아니라 숫자 + 설명 (T-141)", async ({
  page,
}) => {
  await page.goto(`/place/${PNU}/1`);
  // 화면 읽기 이름은 "{지번} {층}" 그대로(지번 위 · 층 아래 두 줄)
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    "가상특별시 가상구 아주긴이름의가상동 1234-5678 1층",
  );
  const summary = page.getByRole("definition").first().locator("xpath=ancestor::dl");
  await expect(summary).toHaveAttribute("aria-label", "요약");
  for (const label of ["거쳐간 업소(2005년 이후)", "폐업 업소 영업기간 중앙값", "지금 영업 중"]) {
    await expect(summary.getByRole("term").filter({ hasText: label })).toBeVisible();
  }
  // 숫자가 설명 위(보이는 순서) — 숫자 칸의 위쪽이 설명 칸보다 위
  const first = summary.locator("div").first();
  const numberBox = await first.getByRole("definition").boundingBox();
  const labelBox = await first.getByRole("term").boundingBox();
  expect(numberBox!.y).toBeLessThan(labelBox!.y);
  await expectNoHorizontalScroll(page);
});

test("층 페이지 360px — 기준율 숨김(층 규모 검증 미통과)", async ({ page }) => {
  await page.goto(`/place/${PNU}/B1`);
  await expect(
    page.getByText(
      "이 정도 규모의 층에서는 과거 폐업 횟수와 폐업률의 관계가 검증 기준을 통과하지 못했어요",
    ),
  ).toBeVisible();
  await expectNoHorizontalScroll(page);
});

test("기록 없는 필지는 기준 월과 함께 안내", async ({ page }) => {
  await page.goto("/place/1121510700100480000");
  await expect(page.getByText("이 필지에는 2026년 11월 기준 인허가 기록이 없어요.")).toBeVisible();
});

test.describe("층 연대기 그림 390px (T-108)", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  for (const floor of ["1", "2"]) {
    test(`${floor}층 — 그림의 연도·막대가 보이고 가로 스크롤 없음`, async ({ page }, testInfo) => {
      await page.goto(`/place/${PNU}/${floor}`);
      const chart = page.getByTestId("floor-chronicle");
      await expect(chart).toBeVisible();
      await expect(chart.getByText("지금")).toBeVisible();
      await expect(chart.getByText("2005", { exact: true })).toBeVisible();
      await expect(chart.locator("[data-kind]").first()).toBeVisible();
      // 연도 글자가 그림 영역 안에 있고 서로 겹치지 않는다
      const boxes = await chart.getByText(/^(19|20)\d\d$/).evaluateAll((els) =>
        els.map((el) => {
          const r = el.getBoundingClientRect();
          return { left: r.left, right: r.right };
        }),
      );
      const page390 = page.viewportSize()!.width;
      for (const [i, box] of boxes.entries()) {
        expect(box.left).toBeGreaterThanOrEqual(0);
        expect(box.right).toBeLessThanOrEqual(page390);
        if (i > 0) expect(box.left).toBeGreaterThan(boxes[i - 1]!.right);
      }
      await expectNoHorizontalScroll(page);
      await chart.screenshot({ path: testInfo.outputPath(`chronicle-${floor}.png`) });
    });
  }

  test("목록은 최근 순 5건, 기록별 정정 버튼 없음", async ({ page }) => {
    await page.goto(`/place/${PNU}/1`);
    const list = page.getByRole("list", { name: "층 이력" });
    await expect(list.getByRole("listitem")).toHaveCount(5);
    await expect(page.getByRole("button", { name: /이 기록 정정 요청/ })).toHaveCount(0);
    await page.getByRole("button", { name: "전체 보기(30건)" }).click();
    await expect(list.getByRole("listitem")).toHaveCount(30);
    await expectNoHorizontalScroll(page);
  });

  test("정정 요청은 시트에서 기록 하나를 골라 보낼 수 있다", async ({ page }) => {
    await page.goto(`/place/${PNU}/1`);
    await page.getByRole("button", { name: "정보가 잘못됐나요?" }).click();
    const sheet = page.getByRole("dialog", { name: "정보 정정 요청" });
    const select = sheet.getByLabel("어느 기록인가요?");
    await expect(select).toHaveValue("");
    // 목록 맨 위(최근 순)와 같은 기록이 첫 선택지다
    const firstName = await page
      .getByRole("list", { name: "층 이력" })
      .getByRole("listitem")
      .first()
      .locator("p")
      .first()
      .textContent();
    const options = await select.locator("option").allTextContents();
    expect(options).toHaveLength(31);
    expect(options[1]).toContain(`${firstName} · `);
    const recordId = await select.locator("option").nth(1).getAttribute("value");
    await select.selectOption(recordId!);
    await sheet.getByLabel("무엇이 잘못됐나요?").fill("가상 예시: 상호가 달라요");
    const [request] = await Promise.all([
      page.waitForRequest(
        (req) => req.method() === "POST" && req.url().endsWith(`/api/v1/places/${PNU}/corrections`),
      ),
      sheet.getByRole("button", { name: "보내기" }).click(),
    ]);
    expect(request.postDataJSON()).toEqual({
      kind: "wrong_info",
      message: "가상 예시: 상호가 달라요",
      floor: "1",
      record_id: Number(recordId),
    });
    await expect(sheet.getByRole("status")).toBeVisible();
    await expectNoHorizontalScroll(page);
  });
});
