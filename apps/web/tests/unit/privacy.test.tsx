// @vitest-environment jsdom
/**
 * 개인정보 안내 `/privacy`의 서비스 메일 보관 문구 (docs/60 §3·§5, 2026-12-03 사용자 결정, T-115).
 */
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import PrivacyPage from "@/app/privacy/page";

afterEach(cleanup);

describe("개인정보 안내 — 서비스 메일 (T-115)", () => {
  it("메일 주소와 내용을 처리 후 1년 보관한 뒤 지운다", () => {
    render(<PrivacyPage />);
    const section = screen.getByRole("region", { name: "서비스 메일" });
    expect(section.textContent).toContain(
      "보낸 메일 주소와 내용을 처리한 뒤 1년 동안 보관했다가 지워요.",
    );
    expect(section.textContent).toContain(
      "메일 주소와 이름은 정정 요청 기록이나 로그에 옮겨 적지 않아요.",
    );
  });

  it("머리말은 화면에서 받지 않는 값만 말한다(메일과 어긋나지 않게)", () => {
    const { container } = render(<PrivacyPage />);
    expect(container.textContent).toContain(
      "회원 가입이 없고 화면에서 이름·연락처·사업장 정보를 받지 않아요.",
    );
    // 실제 주소·전화번호는 없다
    expect(container.textContent).not.toMatch(/@|\d{2,4}-\d{3,4}-\d{4}/);
  });

  it("오류 보고: Sentry로 보내는 것과 보내지 않는 것, 보관 기간 (T-082, 2026-12-04 사용자 확인)", () => {
    render(<PrivacyPage />);
    const section = screen.getByRole("region", { name: "오류 보고" });
    const items = [...section.querySelectorAll("li")].map((li) =>
      li.textContent?.replace(/\s+/g, " ").trim(),
    );
    expect(items).toEqual([
      "API 서버에서 오류가 나거나 정해 둔 작업이 실패하면, 원인을 찾으려고 오류 정보(오류 종류, 코드 위치, 요청 경로(어느 자리 화면인지가 들어갈 수 있어요. 누가 봤는지는 보내지 않아요), 요청 ID, 시각)를 오류 수집 서비스 Sentry로 보내요.",
      "처리가 늦어진 정정 요청이 있으면 열린 요청 수와 지난 일수만 보내요. 요청 내용과 자리는 보내지 않아요.",
      "주소 검색어 같은 주소 뒤쪽 값(쿼리스트링), 정정 요청 내용 같은 요청 본문, 쿠키, 이용자의 IP 주소는 보내지 않아요.",
      "보낸 오류 정보는 Sentry에 최대 90일 보관된 뒤 지워져요.",
      "브라우저에서는 오류를 보내지 않아요.",
    ]);
  });
});
