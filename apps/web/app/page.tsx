import type { Metadata } from "next";
import Link from "next/link";
import { connection } from "next/server";

import { HomeAddressSearch } from "@/components/HomeAddressSearch";
import { DesktopPanel, HomeSheet, type HomeModel } from "@/components/home/HomeDetail";
import { MapEnhance } from "@/components/home/MapEnhance";
import { MapLegend } from "@/components/home/MapLegend";
import { PinList } from "@/components/home/PinCompare";
import { RegionMap } from "@/components/home/RegionMap";
import { RegionTable } from "@/components/home/RegionTable";
import { fetchBizCategories } from "@/lib/biz";
import { fetchHomeCard, fetchRegions } from "@/lib/home";
import { homeHref, parseHomeState, type HomeView, type SearchParams } from "@/lib/home-state";
import { pageRobots } from "@/lib/indexing";
import { TEXT, previewsOf } from "@/lib/regions";
import { HOME_DESCRIPTION, shareMetadata } from "@/lib/share";

// 홈은 색인 허용 범위 (docs/40 §9). 공유 미리보기 (docs/40 §12)
export const metadata: Metadata = {
  ...shareMetadata({ title: null, description: HOME_DESCRIPTION, image: "home" }),
  robots: pageRobots(true),
};

const VIEW_LABELS: Record<HomeView, string> = { map: "지도", table: "표" };

/**
 * 홈 `/` (docs/40 §4.1 환경별 홈, T-121). 요청 때 렌더하고 API 응답만 캐시한다(docs/40 §2).
 * 상태는 URL 하나(`gu`·`tab`·`view`). 서버는 기기를 가르지 않는다 — 같은 URL은 같은 HTML이고,
 * 배치는 CSS(1024px)로만 바꾼다(ADR-027·032). 모바일 시트와 데스크톱 패널은 같은 내용 부품을 쓴다
 */
export default async function HomePage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  await connection();
  const [params, card, regions, biz] = await Promise.all([
    searchParams,
    fetchHomeCard(),
    fetchRegions(),
    fetchBizCategories(),
  ]);
  const state = parseHomeState(
    params,
    regions?.regions.map((item) => item.code) ?? [],
    biz?.categories.map((item) => item.name) ?? [],
  );
  const area = regions
    ? (regions.regions.find((item) => item.code === state.gu) ?? regions.seoul)
    : null;
  const model: HomeModel = { state, regions, area, card, biz };

  return (
    <main className="lg:max-w-wide lg:mx-auto lg:grid lg:grid-cols-[minmax(0,1fr)_26rem] lg:gap-x-10 lg:gap-y-4 lg:px-4 lg:py-6">
      <div className="px-4 pt-3 lg:col-span-2 lg:px-0 lg:pt-0">
        <h1 className="lg:text-headline text-xl leading-snug font-bold tracking-tight">
          계약하기 전에, <span className="text-brand">그 자리를 거쳐 간 가게들</span>을 보세요
        </h1>
        <p className="text-muted mt-2 hidden lg:block">{HOME_DESCRIPTION}</p>
        <div id="address-search" className="lg:max-w-page relative mt-3 scroll-mt-4">
          <HomeAddressSearch />
          {/* 단축키 안내 글자 자리 — 조각이 붙는 환경에서만 채운다(겹쳐 놓아 화면이 밀리지 않는다, T-125) */}
          <span
            data-shortcut-hint
            aria-hidden="true"
            className="text-muted absolute top-0 right-0 hidden text-sm"
          />
        </div>
      </div>

      <section aria-labelledby="map-title" className="space-y-3 px-4 py-3 lg:px-0 lg:py-0">
        <div className="flex flex-wrap items-center justify-between gap-x-3">
          <h2 id="map-title" className="font-bold">
            서울 구별 3년 내 폐업률
          </h2>
          <nav aria-label="지도·표 전환">
            <ul className="flex">
              {(Object.keys(VIEW_LABELS) as HomeView[]).map((view) => {
                const active = state.view === view;
                return (
                  <li key={view}>
                    <Link
                      href={homeHref(state, { view })}
                      aria-current={active ? "page" : undefined}
                      className={`min-h-touch inline-flex items-center border-b-3 px-3 text-sm ${
                        active ? "border-signal font-bold" : "text-muted border-transparent"
                      }`}
                    >
                      {VIEW_LABELS[view]}로 보기
                    </Link>
                  </li>
                );
              })}
            </ul>
          </nav>
        </div>
        {state.gu !== null ? (
          <Link
            href={homeHref(state, { gu: null })}
            className="min-h-touch inline-flex items-center text-sm underline"
          >
            {TEXT.seoul} 보기
          </Link>
        ) : null}
        {regions === null ? (
          <p className="border-line rounded-xl border p-4">구별 지표를 불러오지 못했어요</p>
        ) : state.view === "map" ? (
          <RegionMap regions={regions.regions} state={state} />
        ) : (
          <RegionTable data={regions} state={state} />
        )}
        <MapLegend rateBasis={regions?.closure_rate_basis ?? null} />
        {regions ? (
          <div className="hidden lg:block">
            <PinList state={state} data={regions} headingId="panel-pins" />
          </div>
        ) : null}
      </section>

      {/* 올렸을 때 미리보기·지도 안 화살표 이동·Ctrl+K(⌘K) — (hover: hover) and (pointer: fine)에서만
          불러오는 조각(T-125). 없어도 링크는 그대로 동작한다 */}
      <MapEnhance previews={regions ? previewsOf(regions.regions) : []} />
      <HomeSheet model={model} />
      <DesktopPanel model={model} />
    </main>
  );
}
