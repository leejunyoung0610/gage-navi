// @vitest-environment jsdom
/**
 * 이용약관 초안 (docs/40 §2 `/terms`, T-105). 사용자가 정할 값은 가상 예시로만 넣어 본다.
 */
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { SiteFooter } from "@/components/SiteFooter";
import { TermsBody } from "@/components/TermsBody";
import { SITE_NAME } from "@/lib/share";
import { CHANGE_NOTICE_TEXT, REPOSITORY_URL, TERMS_ARTICLES, TERMS_PENDING } from "@/lib/terms";

afterEach(cleanup);

const allText = () => TERMS_ARTICLES.flatMap((a) => [a.title, ...a.paragraphs]).join("\n");

describe("이용약관 (T-105)", () => {
  it("서비스 이름은 SITE_NAME에서 온다(문자열로 박지 않는다)", () => {
    const { container } = render(<TermsBody />);
    expect(container.textContent).toContain(`${SITE_NAME}(이하 “서비스”)`);
    // 이름은 목적 조항 한 곳에만 — 나머지는 "서비스"
    expect(allText().split(SITE_NAME)).toHaveLength(2);
  });

  it("조항 번호는 순서대로, 개인정보 안내·데이터 방법 링크", () => {
    render(<TermsBody />);
    const headings = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(headings[0]).toBe("제1조 목적");
    expect(headings).toContain("제3조 서비스 성격");
    expect(screen.getByRole("link", { name: "개인정보 안내" }).getAttribute("href")).toBe(
      "/privacy",
    );
    expect(screen.getByRole("link", { name: "데이터와 계산 방법 보기" }).getAttribute("href")).toBe(
      "/methodology",
    );
  });

  it("서비스 성격: 참고 정보이고 예측하지 않는다(ADR-005)", () => {
    const text = allText();
    expect(text).toContain("참고 정보");
    expect(text).toContain("앞날을 예측하지 않아요");
    expect(text).toContain("수수료를 받지 않아요");
  });

  it("고의·중과실까지 빼는 전면 면책 문구가 없다(약관규제법 제7조)", () => {
    const text = allText();
    for (const phrase of [
      "어떠한 책임",
      "일체의 책임",
      "모든 책임",
      "책임지지 않",
      "책임을 지지 않",
      "책임이 없",
      "면책",
      "손해를 배상하지",
    ]) {
      expect(text, phrase).not.toContain(phrase);
    }
  });

  it("금지 표현이 없다 (docs/40 §6)", () => {
    const text = allText();
    for (const banned of [
      "망한 자리",
      "위험한 자리",
      "저주",
      "흉지",
      "대박",
      "승인 보장",
      "대출 확정",
      "100%",
      "무조건",
      "누구나",
      "행정 일괄 정리",
    ]) {
      expect(text).not.toContain(banned);
    }
  });

  it("정하지 않은 값(이메일·시행일)은 지어내지 않고 그리지 않는다", () => {
    expect(TERMS_PENDING).toEqual({ email: null, effectiveDate: null });
    const { container } = render(<TermsBody />);
    const text = container.textContent ?? "";
    expect(text).not.toContain("시행일:");
    expect(text).not.toContain("서비스 전용 이메일");
    expect(text).not.toContain("운영자:");
    expect(text).not.toMatch(/\d{4}년|@|\d{2,4}-\d{3,4}-\d{4}|TODO/);
  });

  it("운영자 줄: 개인 운영, 공개 저장소 링크, 기록 문제는 정정 화면으로", () => {
    render(<TermsBody />);
    const section = screen.getByRole("region", { name: "운영자와 연락 방법" });
    expect(section.textContent).toContain("개인이 운영하는 서비스예요.");
    expect(section.textContent).toContain("계산 코드는 공개돼 있어요.");
    expect(screen.getByRole("link", { name: REPOSITORY_URL }).getAttribute("href")).toBe(
      "https://github.com/leejunyoung0610/gage-navi",
    );
    expect(section.textContent).toContain("“정보가 잘못됐나요?”로 알려 주세요");
  });

  it("값이 정해지면 그 줄을 그린다 (가상 예시)", () => {
    render(
      <TermsBody
        pending={{ email: "mail@example.invalid", effectiveDate: "2099-01-02" }}
        operatorName="가상 운영자"
      />,
    );
    expect(screen.getByText("시행일: 2099년 1월 2일")).toBeTruthy();
    expect(document.body.textContent).toContain("운영자: 가상 운영자");
    expect(
      screen.getByText(
        "그 밖의 문의(권리 침해 신고, 장애 등)는 서비스 전용 이메일 mail@example.invalid로 보내 주세요.",
      ),
    ).toBeTruthy();
  });

  it("약관 변경(7일·불리한 변경 30일) 뒤에 서비스 변경·중단 조항이 같은 방법을 가리킨다", () => {
    const ids = TERMS_ARTICLES.map((a) => a.id);
    expect(ids.indexOf("change")).toBeLessThan(ids.indexOf("service-change"));
    expect(CHANGE_NOTICE_TEXT).toBe(
      "약관을 바꿀 때는 시행 7일 전부터 이 화면에 바뀐 내용, 시행일, 바꾸는 이유를 알려요. 이용자에게 불리한 변경은 30일 전부터 알려요.",
    );
    const stop = TERMS_ARTICLES.find((a) => a.id === "service-change")!;
    expect(stop.paragraphs.join(" ")).toContain("위 약관 변경 조항과 같은 방법으로 미리 알려요");
    expect(stop.paragraphs.join(" ")).not.toMatch(/\d/); // 숫자를 새로 만들지 않는다
  });

  it("푸터에 이용약관 링크", () => {
    render(<SiteFooter />);
    expect(screen.getByRole("link", { name: "이용약관" }).getAttribute("href")).toBe("/terms");
  });
});
