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
    // 이메일 줄(운영자 절)은 그리지 않는다. 정정 조항은 그 절을 가리키기만 한다(T-115)
    const operator = screen.getByRole("region", { name: "운영자와 연락 방법" });
    expect(operator.textContent).not.toContain("서비스 전용 이메일");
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

  it("약관 변경(7일·불리한 변경 30일·전후 비교)과 서비스 변경·중단(끝내는 날 30일 전) 문구 (2026-12-03 사용자 확인)", () => {
    const ids = TERMS_ARTICLES.map((a) => a.id);
    expect(ids.indexOf("change")).toBeLessThan(ids.indexOf("service-change"));
    expect(CHANGE_NOTICE_TEXT).toBe(
      "약관을 바꿀 때는 시행 7일 전부터 이 화면에 바뀐 내용, 시행일, 바꾸는 이유를 알려요. 이용자에게 불리한 변경은 30일 전부터 알려요. 바뀌기 전과 바뀐 뒤의 내용을 나란히 보여 줘요.",
    );
    const stop = TERMS_ARTICLES.find((a) => a.id === "service-change")!;
    expect(stop.paragraphs).toEqual([
      "데이터 갱신이나 운영 사정으로 서비스의 일부가 바뀌거나 멈출 수 있어요.",
      "서비스를 끝내기로 하면 끝내는 날 30일 전부터 이 화면에 알려요.",
    ]);
    const service = TERMS_ARTICLES.find((a) => a.id === "service")!;
    expect(service.paragraphs[0]).toBe(
      "서비스는 공공데이터(행정안전부 인허가 데이터)를 정리해 건물의 층마다 거쳐 간 가게의 기록과, 그 기록을 모아 센 통계(비슷한 자리, 구, 업종별)를 무료로 보여 줘요.",
    );
  });

  it("정정 요청 조항: 7일 목표, 결과를 따로 알리지 않음, 거절하면 그대로, 회신은 서비스 메일 (T-115, 2026-12-03 사용자 확인)", () => {
    const correction = TERMS_ARTICLES.find((a) => a.id === "correction")!;
    expect(correction.paragraphs).toEqual([
      "기록이 사실과 다르거나 권리를 침해할 우려가 있으면 그 화면의 “정보가 잘못됐나요?”로 알려 주세요.",
      "요청은 받은 날부터 7일 안에 처리하는 것을 목표로 해요. 확인되면 그 기록을 화면에서 숨길 수 있어요.",
      "“정보가 잘못됐나요?”로 보낸 요청은 연락처를 받지 않아서 처리 결과를 따로 알려 드리지 못해요. 숨기기로 하면 그 기록이 화면에서 사라지고, 숨기지 않기로 하면 그대로 보여요. 요청 내용에 연락처 같은 개인정보는 적지 말아 주세요.",
      "답을 받아야 하는 권리 침해 신고는 아래 ‘운영자와 연락 방법’의 서비스 전용 이메일로 보내 주세요.",
    ]);
    // 가리키는 절이 실제로 있다
    render(<TermsBody />);
    expect(screen.getByRole("region", { name: "운영자와 연락 방법" })).toBeTruthy();
  });

  it("푸터에 이용약관 링크", () => {
    render(<SiteFooter />);
    expect(screen.getByRole("link", { name: "이용약관" }).getAttribute("href")).toBe("/terms");
  });
});
