// @vitest-environment jsdom
/**
 * 정정 요청 시트 (docs/40 §4.4-6, docs/30 §2 `corrections`). PNU·기록·문구는 가상 예시다.
 */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CorrectionButton, CorrectionProvider } from "@/components/CorrectionSheet";
import { FloorTimeline, type TimelineRecord } from "@/components/FloorTimeline";

import { kindsFor } from "./license-kinds";

const API = "http://api.example.test"; // 가상 예시
const PNU = "1121510700100470001"; // 가상 예시

const RECORD: TimelineRecord = {
  record_id: 1032,
  name: "가상분식",
  license_type: "general_restaurant",
  biz_category: "분식",
  opened_on: "2011-03-02",
  closed_on: "2013-08-30",
  status: "closed",
  status_label: null,
  tenure_days: 912,
  ho_list: [],
  bulk_closure: false,
  bulk_closure_detail: null,
  stale_suspect: false,
};
const OTHER: TimelineRecord = {
  ...RECORD,
  record_id: 2210,
  name: "가상카페",
  opened_on: "2015-01-02",
  closed_on: null,
  status: "open",
};
const HISTORY = [OTHER, RECORD];

const fetchMock = vi.fn();

beforeEach(() => {
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", API);
  vi.stubGlobal("fetch", fetchMock);
  fetchMock.mockResolvedValue(
    new Response(JSON.stringify({ data: { id: 55 }, meta: { request_id: "가상" } }), {
      status: 201,
    }),
  );
});

afterEach(() => {
  cleanup();
  fetchMock.mockReset();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

function renderFloor(floor: string | null = "1") {
  return render(
    <CorrectionProvider pnu={PNU} floor={floor} records={HISTORY} dataAsOf="2026-11-01">
      <FloorTimeline
        history={HISTORY}
        licenseKinds={kindsFor(HISTORY.map((r) => r.license_type))}
        dataAsOf="2026-11-01"
        label="층 이력"
      />
      <CorrectionButton />
    </CorrectionProvider>,
  );
}

const sentBody = () => JSON.parse(fetchMock.mock.calls[0]![1].body as string) as unknown;

describe("CorrectionSheet", () => {
  it("목록에는 기록별 정정 버튼이 없다 (T-108)", () => {
    renderFloor("1");
    expect(screen.queryByRole("button", { name: /이 기록 정정 요청/ })).toBeNull();
    expect(screen.getAllByRole("button", { name: "정보가 잘못됐나요?" })).toHaveLength(1);
  });

  it("시트의 '어느 기록인가요?'는 이 층 전체 + 기록 전부를 목록 순서로", () => {
    renderFloor("1");
    fireEvent.click(screen.getByRole("button", { name: "정보가 잘못됐나요?" }));
    const select = screen.getByLabelText("어느 기록인가요?") as HTMLSelectElement;
    expect(select.value).toBe("");
    expect([...select.options].map((o) => o.text)).toEqual([
      "특정 기록이 아니에요(이 층 전체)",
      "가상카페 · 2015.01 – 지금",
      "가상분식 · 2011.03 – 2013.08",
    ]);
  });

  it("기록을 고르면 층·기록과 함께 보낸다", async () => {
    renderFloor("1");
    fireEvent.click(screen.getByRole("button", { name: "정보가 잘못됐나요?" }));
    fireEvent.change(screen.getByLabelText("어느 기록인가요?"), { target: { value: "1032" } });
    const dialog = screen.getByRole("dialog", { name: "정보 정정 요청" });
    expect(dialog.textContent).toContain("연락처 같은 개인정보는 적지 말아 주세요.");
    // 처리 기한·결과 통지 (docs/60 §3, 2026-12-03 사용자 결정, T-115)
    expect(dialog.textContent).toContain(
      "받은 날부터 7일 안에 처리하는 것을 목표로 해요. 결과는 따로 알려 드리지 못해요. 숨기기로 하면 그 기록이 화면에서 사라져요.",
    );
    fireEvent.click(screen.getByLabelText("기록을 내려 주세요"));
    fireEvent.change(screen.getByLabelText("무엇이 잘못됐나요?"), {
      target: { value: "  가상 예시 메시지  " },
    });
    fireEvent.click(screen.getByRole("button", { name: "보내기" }));
    await screen.findByText("정정 요청을 받았어요. 확인한 뒤 반영할게요.");
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(url).toBe(`${API}/api/v1/places/${PNU}/corrections`);
    expect(init.method).toBe("POST");
    expect(init.headers).toEqual({ "Content-Type": "application/json" });
    expect(sentBody()).toEqual({
      kind: "remove_request",
      message: "가상 예시 메시지",
      floor: "1",
      record_id: 1032,
    });
  });

  it("기록을 고르지 않으면 기록 없이, 필지 페이지는 층 없이", async () => {
    renderFloor(null);
    fireEvent.click(screen.getByRole("button", { name: "정보가 잘못됐나요?" }));
    const select = screen.getByLabelText("어느 기록인가요?") as HTMLSelectElement;
    expect(select.options[0]!.text).toBe("특정 기록이 아니에요(이 필지 전체)");
    fireEvent.change(screen.getByLabelText("무엇이 잘못됐나요?"), {
      target: { value: "가상 예시" },
    });
    fireEvent.click(screen.getByRole("button", { name: "보내기" }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    expect(sentBody()).toEqual({ kind: "wrong_info", message: "가상 예시" });
  });

  it("빈 내용·1,000자 초과는 보내지 않는다", async () => {
    renderFloor();
    fireEvent.click(screen.getByRole("button", { name: "정보가 잘못됐나요?" }));
    const message = screen.getByLabelText("무엇이 잘못됐나요?");
    fireEvent.change(message, { target: { value: "   " } });
    fireEvent.click(screen.getByRole("button", { name: "보내기" }));
    await screen.findByText("내용을 적어 주세요.");
    fireEvent.change(message, { target: { value: "가".repeat(1001) } });
    fireEvent.click(screen.getByRole("button", { name: "보내기" }));
    await screen.findByText("1,000자까지 적을 수 있어요.");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it.each([
    [429, "요청이 많아요. 잠시 후 다시 시도해 주세요."],
    [503, "요청을 보내지 못했어요. 잠시 후 다시 시도해 주세요."],
  ])("오류 %i", async (status, text) => {
    fetchMock.mockResolvedValue(new Response("{}", { status }));
    renderFloor();
    fireEvent.click(screen.getByRole("button", { name: "정보가 잘못됐나요?" }));
    fireEvent.change(screen.getByLabelText("무엇이 잘못됐나요?"), { target: { value: "가상" } });
    fireEvent.click(screen.getByRole("button", { name: "보내기" }));
    expect((await screen.findByRole("alert")).textContent).toBe(text);
  });

  it("Esc·닫기로 닫힌다 (브라우저 confirm 없이 앱 안 시트)", () => {
    renderFloor();
    fireEvent.click(screen.getByRole("button", { name: "정보가 잘못됐나요?" }));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "정보가 잘못됐나요?" }));
    fireEvent.click(screen.getByRole("button", { name: "닫기" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
