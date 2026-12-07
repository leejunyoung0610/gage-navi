/**
 * 새 업종(표시 전용 종류)의 화면 (T-111 화면 PR — docs/40 §4.4·§13.3, 수용 기준 "4종 기록이 층 연대기·타임라인·
 * 건물 단면에 업종 이름과 함께 보인다").
 *
 * - 식당 + 미용실 + PC방 등록취소·전출이 있는 층: 360px·1280px 스크린샷, 가로 스크롤 없음
 * - 미용업·이용업만 있는 층: 기준율 카드 대신 숨김 문구(2026-12-08 사용자 결정)
 * - 홈·방법론 범위 문구는 응답 업종으로
 *
 * API는 tests/e2e/mock-api.mjs(가상 예시 — `MIXED_PNU`)이고, 카카오 지도 SDK는 막는다(외부 호출 없음).
 */
import { expect, test, type Page } from "@playwright/test";

const MIXED_PNU = "1121510700100470003"; // mock-api.mjs와 같은 가상 예시
const CARD = "비슷한 자리의 3년 내 폐업률";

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

/** 본문 안의 모든 요소가 화면 폭 안에 있다(잘림·넘침 없음) */
async function expectMainInsideViewport(page: Page) {
  const width = page.viewportSize()!.width;
  const overflow = await page
    .locator("main")
    .evaluate(
      (main, w) =>
        [...main.querySelectorAll("*")]
          .map((el) => el.getBoundingClientRect())
          .filter((r) => r.width > 0 && (r.left < -0.5 || r.right > w + 0.5)).length,
      width,
    );
  expect(overflow).toBe(0);
}

for (const viewport of [
  { width: 360, height: 780 },
  { width: 1280, height: 900 },
]) {
  test.describe(`새 업종이 있는 층 ${viewport.width}px`, () => {
    test.use({
      viewport,
      isMobile: viewport.width < 1024,
      hasTouch: viewport.width < 1024,
    });

    test("식당 + 미용실 + PC방 — 업종·그룹·등록취소·전출이 글자로 보이고 가로 스크롤 없음", async ({
      page,
    }, testInfo) => {
      await page.goto(`/place/${MIXED_PNU}/1`);
      // 이 층 기록의 업종: 그룹마다 모양 + 그룹 이름 + 업종 화면 이름·기록 수
      const kinds = page.getByRole("list", { name: "이 층 기록의 업종" });
      await expect(kinds.getByRole("listitem")).toHaveText([
        "음식점·제과점 일반음식점 2건",
        "미용·이용 미용업 1건",
        "노래방·PC방 PC방 2건",
      ]);
      // 타임라인: 그룹이 셋이라 기록마다 그룹 배지, PC방은 업태 자리에 화면 이름
      const list = page.getByRole("list", { name: "층 이력" });
      await expect(list.getByRole("listitem")).toHaveCount(5);
      const item = (name: string) => list.getByRole("listitem").filter({ hasText: name });
      await expect(item("가상미용실").getByTestId("group-badge")).toHaveText("미용·이용");
      await expect(item("가상미용실")).toContainText("일반미용업");
      await expect(item("가상식당").getByTestId("group-badge")).toHaveText("음식점·제과점");
      await expect(item("가상PC방2").getByTestId("group-badge")).toHaveText("노래방·PC방");
      await expect(item("가상PC방2").getByText("PC방", { exact: true })).toBeVisible();
      // 등록취소·전출은 응답 이름으로, 폐업으로 세지 않는다
      await expect(item("가상PC방2").getByText("전출", { exact: true })).toBeVisible();
      const cancelled = list.getByRole("listitem").filter({ hasText: "등록취소" });
      await expect(cancelled).toHaveCount(1);
      await expect(cancelled).toContainText("2003.05 – 2008.11");
      const chart = page.getByTestId("floor-chronicle");
      await expect(chart).toHaveAttribute(
        "aria-label",
        "기록 4건의 영업 기간 그림이에요. 영업 중 2건, 폐업 1건, 등록취소 1건, 폐업 처리 몰린 날 0일.",
      );
      await expect(page.getByText("폐업·등록취소(끝 선)")).toBeVisible();
      await expect(page.getByText("날짜를 알 수 없는 기록 1건은 그림에 없어요.")).toBeVisible();
      // 식품 기록이 있는 층: 카드 + 기준 문구
      const card = page.getByRole("region", { name: CARD });
      await expect(card.getByTestId("base-rate-basis")).toHaveText("음식점·제과점 기록 기준");
      // 종류 코드는 화면에 없다
      await expect(page.locator("main")).not.toContainText(/beauty|pc_room|general_restaurant/);

      await expectNoHorizontalScroll(page);
      await expectMainInsideViewport(page);
      await page.screenshot({
        path: testInfo.outputPath(`t111-floor-mixed-${viewport.width}.png`),
        fullPage: true,
      });
    });

    test("미용업·이용업만 있는 층 — 기준율 카드 대신 숨김 문구", async ({ page }, testInfo) => {
      await page.goto(`/place/${MIXED_PNU}/2`);
      await expect(
        page.getByText("이 층에는 음식점 기록이 없어 폐업률 기준을 보여 주지 않아요."),
      ).toBeVisible();
      await expect(page.getByRole("region", { name: CARD })).toHaveCount(0);
      await expect(page.locator("main")).not.toContainText(/\d+\.\d%/);
      // 한 그룹뿐이라 타임라인 배지는 없고, 업종은 "이 층 기록의 업종"에
      await expect(page.getByRole("list", { name: "층 이력" }).getByTestId("group-badge")).toHaveCount(0);
      await expect(page.getByRole("list", { name: "이 층 기록의 업종" })).toHaveText(
        "미용·이용 미용업 1건, 이용업 1건",
      );
      await expectNoHorizontalScroll(page);
      await expectMainInsideViewport(page);
      await page.screenshot({
        path: testInfo.outputPath(`t111-floor-display-only-${viewport.width}.png`),
        fullPage: true,
      });
    }); // prettier-ignore

    test("건물 단면 — 영업 중 업종 이름에 미용업", async ({ page }, testInfo) => {
      await page.goto(`/place/${MIXED_PNU}`);
      const floors = page.getByRole("list", { name: "층 목록(위층부터)" });
      await expect(floors.getByRole("link", { name: /^2층 지금 영업 중 1곳 미용업 기록 2건/ })).toBeVisible();
      await expect(
        floors.getByRole("link", { name: /^1층 지금 영업 중 2곳 일반음식점, 미용업 기록 5건/ }),
      ).toBeVisible();
      await expectNoHorizontalScroll(page);
      await page.screenshot({ path: testInfo.outputPath(`t111-building-${viewport.width}.png`) });
    }); // prettier-ignore
  });
}

test("홈·방법론 범위 문구는 응답 업종으로 (docs/40 §13.6)", async ({ page }) => {
  await page.goto("/methodology");
  await expect(page.locator("main")).toContainText(
    "서울의 6개 업종(일반음식점·휴게음식점·제과점영업·미용업·이용업·인터넷컴퓨터게임시설제공업(PC방))을 공공데이터포털에서 받아 써요.",
  );
  await expect(page.locator("main")).toContainText("이력에는 위 6개 업종의 인허가 기록만 있어요.");
  await page.goto("/");
  await expect(page.getByText(/서울 일반음식점·휴게음식점·제과점·미용업·이용업·PC방 ·/).first()).toBeAttached();
}); // prettier-ignore
