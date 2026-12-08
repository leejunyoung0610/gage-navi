/**
 * e2e-full — 정정 요청 → 관리자 숨김 → on-demand 재생성 → 화면 반영 (docs/50 §7 Gate 1·§8, T-037).
 *
 * 실제 스택(db + api + web 프로덕션 빌드)에 대고 돈다(playwright.full.config.ts). 데이터는
 * `services/api/tests/e2e_full_seed.py`의 가상 예시이고, 관리자 계정은 시드가 만든 시험용 값
 * (`E2E_ADMIN_USERNAME`·`E2E_ADMIN_PASSWORD` — 실행마다 새로 만든 값, 출력하지 않는다)이다.
 * 외부 API는 부르지 않는다(카카오 지도 SDK는 막는다). 정정 요청 본문에 연락처를 쓰지 않는다.
 *
 * 층 페이지는 API 응답을 1일 캐시한다(`lib/place.ts`의 `next.revalidate`). 그래서 숨긴 뒤 화면이 바뀌는 것은
 * API가 웹 `/api/revalidate`를 불러 그 캐시를 지웠기 때문이다 — 숨김 응답의 `revalidated: true`가 그 호출의
 * 성공이다. 관리자 호출은 docs/runbooks/corrections.md 1~4·8절과 같다.
 */
import {
  expect,
  request as playwrightRequest,
  test,
  type APIRequestContext,
} from "@playwright/test";

import type { components } from "../../lib/api/types";

type CorrectionList = components["schemas"]["CorrectionList"];
type CorrectionResponse = components["schemas"]["CorrectionResponse"];
type ResolveResponse = components["schemas"]["ResolveResponse"];
type FloorResponse = components["schemas"]["FloorResponse"];

// services/api/tests/e2e_full_seed.py와 같은 가상 예시 값
const PNU = "1121510700100990001";
const FLOOR = "1";
const TARGET = "가상 예시 카페";
const OTHERS = ["가상 예시 분식", "가상 예시 국숫집"];

const API_URL = (process.env.E2E_FULL_API_URL ?? "http://localhost:8000").replace(/\/+$/, "");
const ADMIN = {
  username: process.env.E2E_ADMIN_USERNAME ?? "",
  password: process.env.E2E_ADMIN_PASSWORD ?? "",
};
const CSRF = { "X-Admin-Request": "1" };

test.beforeEach(async ({ page }) => {
  await page.route("**/dapi.kakao.com/**", (route) => route.abort());
});

/** 관리자 로그인. 세션 쿠키는 `Secure`라 http 주소에서는 받은 값을 `Cookie` 헤더로 직접 붙인다 */
async function adminLogin(api: APIRequestContext): Promise<Record<string, string>> {
  const response = await api.post("/admin/v1/login", { data: ADMIN, headers: CSRF });
  expect(response.status(), "관리자 로그인").toBe(200);
  const setCookie = response
    .headersArray()
    .find((h) => h.name.toLowerCase() === "set-cookie" && h.value.startsWith("gn_admin_session="));
  expect(setCookie, "세션 쿠키").toBeDefined();
  return { Cookie: setCookie!.value.split(";")[0]! };
}

test("정정 요청 → 관리자 숨김 → on-demand 재생성 → 화면 반영", async ({ page }) => {
  expect(ADMIN.username && ADMIN.password, "E2E_ADMIN_USERNAME·E2E_ADMIN_PASSWORD").toBeTruthy();
  const history = page.getByRole("list", { name: "층 이력" });

  // 1. 층 페이지 — 가상 예시 기록 3건이 보인다(이때 웹이 API 응답을 캐시한다)
  await page.goto(`/place/${PNU}/${FLOOR}`);
  for (const name of [TARGET, ...OTHERS]) await expect(history.getByText(name)).toBeVisible();

  // 2. 화면에서 정정 요청 — 브라우저가 실제 API로 보낸다(CORS 포함)
  await page.getByRole("button", { name: "정보가 잘못됐나요?" }).click();
  const sheet = page.getByRole("dialog", { name: "정보 정정 요청" });
  const select = sheet.getByLabel("어느 기록인가요?");
  const recordId = Number(
    await select.locator("option", { hasText: TARGET }).getAttribute("value"),
  );
  expect(recordId).toBeGreaterThan(0);
  await select.selectOption(String(recordId));
  await sheet.getByLabel("무엇이 잘못됐나요?").fill("가상 예시: e2e-full 정정 흐름 시험");
  const [created] = await Promise.all([
    page.waitForResponse(
      (r) =>
        r.request().method() === "POST" &&
        r.url() === `${API_URL}/api/v1/places/${PNU}/corrections`,
    ),
    sheet.getByRole("button", { name: "보내기" }).click(),
  ]);
  expect(created.status()).toBe(201);
  const correctionId = ((await created.json()) as CorrectionResponse).data.id;
  await expect(sheet.getByRole("status")).toBeVisible();

  // 3. 관리자 — 열린 요청에서 찾아 그 기록을 숨긴다
  const api = await playwrightRequest.newContext({ baseURL: API_URL });
  try {
    const session = await adminLogin(api);
    const open = await api.get("/admin/v1/corrections?status=open&limit=100", {
      headers: session,
    });
    expect(open.status()).toBe(200);
    const item = ((await open.json()) as CorrectionList).data.find((c) => c.id === correctionId);
    expect(item).toMatchObject({ pnu: PNU, floor: FLOOR, record_id: recordId, status: "open" });

    const resolved = await api.post(`/admin/v1/corrections/${correctionId}/resolve`, {
      data: { action: "suppress_record", note: "가상 예시 판단: e2e-full 시험" },
      headers: { ...session, ...CSRF },
    });
    expect(resolved.status()).toBe(200);
    // revalidated: API가 웹 /api/revalidate(비밀 헤더)를 불러 성공했다
    expect(((await resolved.json()) as ResolveResponse).data).toEqual({
      id: correctionId,
      status: "resolved",
      revalidated: true,
    });

    // API에서는 바로 빠진다
    const floor = await api.get(`/api/v1/places/${PNU}/floors/${FLOOR}`);
    const names = ((await floor.json()) as FloorResponse).data.history.map((r) => r.name);
    expect(names.sort()).toEqual([...OTHERS].sort());

    const logout = await api.post("/admin/v1/logout", { headers: { ...session, ...CSRF } });
    expect(logout.status()).toBe(204);
  } finally {
    await api.dispose();
  }

  // 4. 화면 반영 — 다시 열면 숨긴 기록이 없고 다른 기록은 그대로다
  await expect(async () => {
    await page.reload();
    await expect(history.getByText(OTHERS[0]!)).toBeVisible();
    await expect(history.getByText(TARGET)).toHaveCount(0);
  }).toPass({ timeout: 15_000 });
  for (const name of OTHERS) await expect(history.getByText(name)).toBeVisible();
  // 정정 시트의 선택지에서도 빠진다(같은 응답으로 그린다)
  await page.getByRole("button", { name: "정보가 잘못됐나요?" }).click();
  await expect(
    page.getByRole("dialog", { name: "정보 정정 요청" }).locator("option", { hasText: TARGET }),
  ).toHaveCount(0);
});
