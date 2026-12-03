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
});
