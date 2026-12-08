import { defineConfig } from "@playwright/test";

/**
 * e2e-full (docs/50 §8, T-037): 이미 떠 있는 **실제 스택**(db + api + web 프로덕션 빌드)에 대고 돈다.
 * 서버를 띄우지 않는다 — 스택·마이그레이션·가상 예시 시드 순서는 `.github/workflows/ci.yml`의 e2e-full.
 * 주소 기본값은 docker-compose.yml의 web :3000·api :8000이고, 다른 포트로 띄웠으면 `E2E_FULL_WEB_URL`·
 * `E2E_FULL_API_URL`로 준다. 숨김이 DB에 남아 같은 시드로 두 번 돌 수 없으므로 재시도하지 않는다
 * (다시 돌릴 때는 시드부터 다시 넣는다).
 */
const webUrl = process.env.E2E_FULL_WEB_URL ?? "http://localhost:3000";

export default defineConfig({
  testDir: "./tests/e2e-full",
  forbidOnly: !!process.env.CI,
  retries: 0,
  workers: 1,
  reporter: process.env.CI ? [["github"], ["list"]] : "list",
  use: {
    baseURL: webUrl,
    trace: "retain-on-failure",
  },
  projects: [
    {
      // 모바일 뷰포트 390×844 (docs/50 §1)
      name: "mobile-chromium",
      use: {
        browserName: "chromium",
        viewport: { width: 390, height: 844 },
        isMobile: true,
        hasTouch: true,
      },
    },
  ],
});
