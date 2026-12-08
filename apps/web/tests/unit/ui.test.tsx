// @vitest-environment jsdom
/**
 * 공통 ui 부품 5개 (T-123 수용 기준): 역할·라벨·포커스 표시,
 * Chip 선택 상태는 색만이 아니라 aria-pressed·글자로도. 숫자는 모두 가상 예시다.
 */
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  Button,
  Chip,
  Container,
  PANEL,
  PAGE_MAIN,
  Panel,
  Section,
  StatBlock,
  TYPE,
} from "@/components/ui";
import { FOCUS_RING } from "@/components/ui/focus";

afterEach(cleanup);

function expectFocusRing(el: HTMLElement) {
  for (const cls of FOCUS_RING.split(" ")) expect(el.className).toContain(cls);
}

describe("Container", () => {
  it("기본 폭은 page(45rem), wide를 고르면 72.5rem", () => {
    const { rerender } = render(<Container>본문</Container>);
    expect(screen.getByText("본문").className).toContain("max-w-page");
    rerender(<Container width="wide">본문</Container>);
    expect(screen.getByText("본문").className).toContain("max-w-wide");
    expect(screen.getByText("본문").className).not.toContain("max-w-page");
  });
});

describe("Section", () => {
  it("제목으로 이름 붙은 region과 제목 단계", () => {
    render(
      <Section title="동네" level={3}>
        <p>내용</p>
      </Section>,
    );
    const region = screen.getByRole("region", { name: "동네" });
    expect(region.contains(screen.getByText("내용"))).toBe(true);
    expect(screen.getByRole("heading", { level: 3, name: "동네" })).toBeTruthy();
  });
});

describe("Panel (T-141 면)", () => {
  it("제목이 있으면 그 제목으로 이름 붙은 region, 면 제목 글자 역할", () => {
    render(
      <Panel title="알아 둘 점" description="한 줄 설명">
        <p>내용</p>
      </Panel>,
    );
    const region = screen.getByRole("region", { name: "알아 둘 점" });
    expect(region.contains(screen.getByText("내용"))).toBe(true);
    for (const cls of PANEL.split(" ")) expect(region.className).toContain(cls);
    const heading = screen.getByRole("heading", { level: 2, name: "알아 둘 점" });
    expect(heading.className).toBe(TYPE.sectionTitle);
    expect(screen.getByText("한 줄 설명").className).toContain("text-muted");
  });

  it("제목 없이 label로 region 이름", () => {
    render(
      <Panel label="요약">
        <p>숫자</p>
      </Panel>,
    );
    expect(screen.getByRole("region", { name: "요약" })).toBeTruthy();
    expect(screen.queryByRole("heading")).toBeNull();
  });

  it("면은 그림자를 쓰지 않고, 좁은 화면은 화면 폭(둥근 모서리는 640px부터), 본문은 좌우 여백 없이", () => {
    expect(PANEL).not.toMatch(/\bshadow/);
    expect(PANEL).toMatch(/\bsm:rounded-2xl\b/);
    expect(PANEL).not.toMatch(/(^| )rounded/);
    expect(PAGE_MAIN).toMatch(/\bsm:px-4\b/);
    expect(PAGE_MAIN).not.toMatch(/(^| )px-/);
  });
});

describe("TYPE (T-141 글자 역할)", () => {
  it("면 제목은 본문(17px)보다 크고 굵다 — 제목이 본문 크기이던 것을 막는다", () => {
    expect(TYPE.sectionTitle).toMatch(/\btext-xl\b/);
    expect(TYPE.sectionTitle).toMatch(/\bfont-bold\b/);
    expect(TYPE.pageTitle).toMatch(/\btext-2xl\b/);
    expect(TYPE.stat).toMatch(/\btabular-nums\b/);
  });
});

describe("Button", () => {
  it("버튼 역할·글자 라벨, 기본 type=button, 터치 영역과 포커스 표시", () => {
    const onClick = vi.fn();
    render(<Button onClick={onClick}>주소 찾기</Button>);
    const button = screen.getByRole("button", { name: "주소 찾기" });
    expect(button.getAttribute("type")).toBe("button");
    expect(button.className).toContain("min-h-touch");
    expectFocusRing(button);
    button.focus();
    expect(document.activeElement).toBe(button);
    fireEvent.click(button);
    expect(onClick).toHaveBeenCalledOnce();
  });

  it("상태 색은 brand-hover", () => {
    render(<Button>보내기</Button>);
    expect(screen.getByRole("button").className).toContain("hover:bg-brand-hover");
  });

  it("보조 버튼은 테두리, 꺼진 버튼은 누를 수 없다", () => {
    const onClick = vi.fn();
    render(
      <Button variant="secondary" disabled onClick={onClick}>
        닫기
      </Button>,
    );
    const button = screen.getByRole("button", { name: "닫기" });
    expect(button.dataset.variant).toBe("secondary");
    fireEvent.click(button);
    expect(onClick).not.toHaveBeenCalled();
  });
});

describe("Chip", () => {
  it("선택 상태를 aria-pressed와 글자(✓)로도 전한다 — 색만이 아니다", () => {
    const { rerender } = render(<Chip selected={false}>한식</Chip>);
    const chip = screen.getByRole("button", { name: "한식" });
    expect(chip.getAttribute("aria-pressed")).toBe("false");
    expect(chip.textContent).not.toContain("✓");

    rerender(<Chip selected>한식</Chip>);
    const on = screen.getByRole("button", { name: "한식", pressed: true });
    expect(on.textContent).toContain("✓");
    expect(on.className).toContain("font-bold");
  });

  it("signal은 선택 표시 테두리에만 쓴다(글자 색 아님)", () => {
    render(<Chip selected>카페</Chip>);
    const chip = screen.getByRole("button", { name: "카페" });
    expect(chip.className).toContain("border-signal");
    expect(chip.className).not.toMatch(/\btext-signal\b/);
  });

  it("터치 영역과 포커스 표시, 누르면 알린다", () => {
    const onClick = vi.fn();
    render(
      <Chip selected={false} onClick={onClick}>
        제과
      </Chip>,
    );
    const chip = screen.getByRole("button", { name: "제과" });
    expect(chip.className).toContain("min-h-touch");
    expectFocusRing(chip);
    fireEvent.click(chip);
    expect(onClick).toHaveBeenCalledOnce();
  });
});

describe("StatBlock", () => {
  it("건수: lib/format.ts 표기 + 단위 + 한 줄 설명, 설명으로 이름 붙은 group", () => {
    render(
      <StatBlock
        stat={{ kind: "count", value: 14532, unit: "건" }}
        description="기록 수"
        missingText="아직 계산하지 않았어요"
      />,
    );
    const group = screen.getByRole("group", { name: "기록 수" });
    expect(group.querySelector("[data-part=number]")?.textContent).toBe("14,532");
    expect(group.querySelector("[data-part=unit]")?.textContent).toBe("건");
  });

  it("비율: API 소수 문자열을 formatRate로(가상 예시 0.4340 → 43.4%)", () => {
    render(
      <StatBlock
        stat={{ kind: "rate", value: "0.4340" }}
        description="3년 내 폐업률(참고)"
        missingText="표본이 적어요"
      />,
    );
    const group = screen.getByRole("group", { name: "3년 내 폐업률(참고)" });
    expect(group.querySelector("[data-part=number]")?.textContent).toBe("43.4");
    expect(group.querySelector("[data-part=unit]")?.textContent).toBe("%");
  });

  it("값이 없으면 숫자를 지어내지 않고 안내 글자를 쓴다(ADR-003)", () => {
    render(<StatBlock stat={null} description="3년 내 폐업률" missingText="표본이 적어요" />);
    const group = screen.getByRole("group", { name: "3년 내 폐업률" });
    expect(group.textContent).toContain("표본이 적어요");
    expect(group.querySelector("[data-part=number]")).toBeNull();
    expect(group.querySelector("[data-part=missing]")?.textContent).toBe("표본이 적어요");
  });
});
