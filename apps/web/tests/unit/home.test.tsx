// @vitest-environment jsdom
/**
 * 홈·공통 레이아웃·공유 미리보기 (docs/40 §3·§4.1·§12, T-107 수용 기준).
 * 숫자·주소는 모두 가상 예시다 — 실제 값과 일부러 다르게 넣어 화면 숫자가 응답에서 나오는지 본다.
 */
import { cleanup, render, screen, within } from "@testing-library/react";
import type { Metadata } from "next";
import { afterEach, describe, expect, it, vi } from "vitest";

import { HomeCoverage, coverageScope } from "@/components/HomeCoverage";
import { SiteFooter } from "@/components/SiteFooter";
import { MENU, SiteHeader } from "@/components/SiteHeader";
import type { FloorData, Lookup, PlaceData } from "@/lib/place";
import { OG_IMAGES } from "@/lib/share";

import { kindsFor } from "./license-kinds";

const place = vi.hoisted(() => ({
  fetchFloor: vi.fn<(pnu: string, floor: string) => Promise<Lookup<FloorData>>>(),
  fetchPlace: vi.fn<(pnu: string) => Promise<Lookup<PlaceData>>>(),
}));
vi.mock("@/lib/place", async (original) => ({ ...(await original()), ...place }));

afterEach(cleanup);

const PNU = "1121510700100470001";
const LABEL = "서울특별시 가상구 가상동 47-1";
const BANNED = ["/funding", "/closure", "/profile"];

describe("헤더·푸터 (docs/40 §3, ADR-030)", () => {
  it("보류 모듈 메뉴가 없고 데이터와 방법 메뉴가 있어요", () => {
    render(<SiteHeader />);
    const nav = screen.getByRole("navigation", { name: "주 메뉴" });
    const links = within(nav).getAllByRole("link");
    expect(links.map((a) => a.textContent)).toEqual(["자리 이력", "데이터와 방법"]);
    expect(links.map((a) => a.getAttribute("href"))).toEqual(["/", "/methodology"]);
    expect(MENU.some((item) => BANNED.includes(item.href))).toBe(false);
  });

  it("푸터에 공고 기관과 보류 모듈 링크가 없어요", () => {
    const { container } = render(<SiteFooter />);
    expect(container.textContent).toContain("데이터 출처: 행정안전부 인허가 데이터");
    expect(container.textContent).not.toContain("공고 기관");
    const hrefs = [...container.querySelectorAll("a")].map((a) => a.getAttribute("href"));
    expect(hrefs.some((href) => BANNED.includes(href ?? ""))).toBe(false);
  });
});

describe("홈 데이터 규모 (docs/40 §4.1)", () => {
  it("업종 목록이 없으면(응답 없음·예전 응답) 업종 이름을 지어내지 않고 '서울'만 써요 (T-111)", () => {
    expect(coverageScope(null)).toBe("서울");
    const old = { record_count: 1, parcel_count: 1, data_as_of: "2031-02-03" };
    expect(coverageScope(old as unknown as Parameters<typeof coverageScope>[0])).toBe("서울");
    render(<HomeCoverage coverage={null} />);
    const scope = screen.getByText(/기준일 아직 계산하지 않았어요/).closest("p")!;
    expect(scope.textContent).toMatch(/^서울 · /);
    expect(scope.textContent).not.toMatch(/음식점|식품/);
  });

  it("기록 수·필지 수·기준일을 응답에서 그려요", () => {
    render(
      <HomeCoverage
        coverage={{
          record_count: 12345,
          parcel_count: 678,
          data_as_of: "2031-02-03",
          // 가상 예시
          record_breakdown: {
            total: 12400,
            without_pnu: 30,
            no_fixed_place: 30,
            without_pnu_and_no_fixed_place: 5,
            suppressed: 0,
          },
          // 응답처럼 등록표에서 만든 업종 (가상 예시 조합)
          license_kinds: kindsFor(["general_restaurant", "bakery", "beauty", "pc_room"]),
        }}
      />,
    );
    // 범위 문구는 응답 업종의 화면 이름으로 (docs/40 §4.1·§13.6, T-111)
    expect(screen.getByText(/서울 일반음식점·제과점·미용업·PC방 ·/)).toBeTruthy();
    expect(screen.getByText("12,345건")).toBeTruthy();
    expect(screen.getByText("678곳")).toBeTruthy();
    expect(screen.getByText("건물(필지)")).toBeTruthy();
    expect(screen.getByText(/2031년 2월 3일 기준/)).toBeTruthy();
  });

  it("응답이 없으면 숫자 자리에 '아직 계산하지 않았어요'", () => {
    const { container } = render(<HomeCoverage coverage={null} />);
    expect(screen.getAllByText("아직 계산하지 않았어요")).toHaveLength(2);
    expect(container.textContent).toContain("기준일 아직 계산하지 않았어요");
    expect(container.textContent).not.toMatch(/\d/);
  });
});

describe("공유 미리보기 (docs/40 §12)", () => {
  function ogImage(meta: Metadata): string | undefined {
    const images = meta.openGraph?.images;
    const first = Array.isArray(images) ? images[0] : images;
    return typeof first === "object" && first !== null && "url" in first
      ? String(first.url)
      : undefined;
  }

  it("홈: 설명과 홈 OG 이미지", async () => {
    const home = await import("@/app/page");
    expect(home.metadata.description).toMatch(/인허가 공공데이터/);
    expect(ogImage(home.metadata)).toBe(OG_IMAGES.home);
  });

  it("층: 제목·설명(기록 수)과 층 OG 이미지, 상호 없음", async () => {
    const floorPage = await import("@/app/place/[pnu]/[floor]/page");
    place.fetchFloor.mockResolvedValueOnce({
      kind: "ok",
      dataAsOf: "2026-10-07",
      data: {
        pnu: PNU,
        floor: "B1",
        jibun_label: LABEL,
        summary: { record_count: 1234 },
        history: [{ name: "가상상호" }],
      } as unknown as FloorData,
    });
    const meta = await floorPage.generateMetadata({
      params: Promise.resolve({ pnu: PNU, floor: "B1" }),
    });
    expect(meta.title).toBe(`${LABEL} 지하 1층 가게 이력`);
    expect(meta.description).toBe(
      // 기록 수에 식품 밖 업종도 들어 "식품 업소"를 뺐다 (T-111, docs/40 §12)
      `${LABEL} 지하 1층의 인허가 기록 1,234건과 영업 기간이에요.`,
    );
    expect(ogImage(meta)).toBe(OG_IMAGES.floor);
    expect(JSON.stringify(meta)).not.toContain("가상상호");
  });

  it("필지·방법론·개인정보: 제목과 설명", async () => {
    const placePage = await import("@/app/place/[pnu]/page");
    place.fetchPlace.mockResolvedValueOnce({
      kind: "ok",
      dataAsOf: "2026-10-07",
      data: { pnu: PNU, jibun_label: LABEL } as PlaceData,
    });
    const parcel = await placePage.generateMetadata({ params: Promise.resolve({ pnu: PNU }) });
    expect(parcel.description).toBe(`${LABEL} 인허가 기록과 층별 이력이에요.`);
    const methodology = (await import("@/app/methodology/page")).metadata;
    const privacy = (await import("@/app/privacy/page")).metadata;
    for (const meta of [parcel, methodology, privacy]) {
      expect(meta.title).toBeTruthy();
      expect(meta.description).toBeTruthy();
    }
  });
});
