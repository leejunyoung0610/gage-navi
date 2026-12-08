import Link from "next/link";

import { HomeCoverage } from "@/components/HomeCoverage";
import { AreaDetail } from "@/components/home/AreaDetail";
import { BizSection } from "@/components/home/BizSection";
import { ExamplePlaceLink, HomeFeatures } from "@/components/home/HomeExtras";
import { FloorScaleRates } from "@/components/home/FloorScaleRates";
import { HomeKeyNumbers } from "@/components/home/HomeKeyNumbers";
import { PinControl, PinList } from "@/components/home/PinCompare";
import { PANEL, TYPE } from "@/components/ui";
import type { BizCategoriesData } from "@/lib/biz";
import type { HomeCard } from "@/lib/home";
import { homeHref, type HomeState, type HomeTab } from "@/lib/home-state";
import { TEXT, type RegionItem, type RegionsData } from "@/lib/regions";
import { HOME_DESCRIPTION } from "@/lib/share";

/** 홈 상세가 쓰는 값 한 벌 (두 배치가 나눠 쓴다 — docs/40 §4.1) */
export interface HomeModel {
  state: HomeState;
  regions: RegionsData | null;
  /** 고른 구, 없으면 서울 전체. 응답이 없으면 `null` */
  area: RegionItem | null;
  card: HomeCard;
  /** 업종 응답 (T-119). 읽지 못하면 `null` */
  biz: BizCategoriesData | null;
}

/** 고른 곳이 구이면 서울 값(각주·비교용), 서울이면 `null` */
function seoulOf(model: HomeModel): RegionItem | null {
  return model.state.gu !== null && model.regions ? model.regions.seoul : null;
}

export function areaName(model: HomeModel): string {
  return model.area && model.state.gu !== null ? model.area.name : TEXT.seoul;
}

function KeyNumbers({ model }: { model: HomeModel }) {
  if (!model.area || !model.regions) {
    return <p className="font-semibold">{TEXT.notYet}</p>;
  }
  return (
    <HomeKeyNumbers
      area={model.area}
      seoul={seoulOf(model)}
      countBasis={model.regions.count_basis}
      rateBasis={model.regions.closure_rate_basis}
    />
  );
}

function Area({ model, prefix }: { model: HomeModel; prefix: string }) {
  if (!model.area || !model.regions) {
    return <p>{TEXT.notYet}</p>;
  }
  return (
    <AreaDetail
      area={model.area}
      seoul={seoulOf(model)}
      basis={model.regions.closure_rate_basis}
      headingId={`${prefix}-area`}
    />
  );
}

function Extras({ model, prefix }: { model: HomeModel; prefix: string }) {
  return (
    <>
      <FloorScaleRates
        byFloorScale={model.card.byFloorScale}
        data={model.card.data}
        headingId={`${prefix}-floor-scale`}
      />
      <ExamplePlaceLink />
      <HomeFeatures headingId={`${prefix}-features`} />
      <HomeCoverage coverage={model.card.coverage} headingId={`${prefix}-coverage`} />
    </>
  );
}

/**
 * 모바일 시트 (docs/40 §4.1, 1024px 미만). 접힘 = 고른 곳 + 핵심 숫자 4개, 펼침 = `<details>` —
 * JS 없이 열고 닫는다. 지도 아래에 붙어 화면 아래(하단 탭 위)에 머문다. 비교(`pin`)가 있으면 접힘에도 목록을 둔다
 */
export function HomeSheet({ model }: { model: HomeModel }) {
  return (
    <section
      aria-labelledby="sheet-title"
      className="border-line bg-raised sticky bottom-16 z-20 max-h-[75dvh] overflow-y-auto rounded-t-2xl border border-b-0 px-5 pt-3 pb-1 lg:hidden"
    >
      <h2 id="sheet-title" className="text-xl font-bold">
        {areaName(model)}
      </h2>
      <PinControl state={model.state} name={areaName(model)} />
      {model.regions ? (
        // pin이 든 링크를 열면 접힘 상태에서도 비교 목록을 보여 준다(docs/40 §4.1 T-125)
        <div className="mt-1">
          <PinList state={model.state} data={model.regions} headingId="sheet-pins" />
        </div>
      ) : null}
      <div className="mt-1">
        <KeyNumbers model={model} />
      </div>
      <details className="group">
        <summary className="min-h-touch text-brand flex cursor-pointer items-center font-semibold">
          <span className="group-open:hidden">자세히 보기</span>
          <span className="hidden group-open:inline">접기</span>
        </summary>
        <div className="divide-line divide-y *:py-5 [&>*:first-child]:pt-2">
          <p className="text-muted">{HOME_DESCRIPTION}</p>
          <Area model={model} prefix="sheet" />
          <BizSection
            data={model.biz}
            state={model.state}
            areaName={areaName(model)}
            headingId="sheet-biz"
          />
          <Extras model={model} prefix="sheet" />
        </div>
      </details>
    </section>
  );
}

// "area" 탭 이름은 "폐업률"(2026-12-03 사용자 결정 — 법정동 목록으로 읽히지 않게). URL 값은 그대로
const TAB_LABELS: Record<HomeTab, string> = { summary: "요약", area: "폐업률", biz: "업종" };

/**
 * 데스크톱 오른쪽 상세 (docs/40 §4.1, 1024px 이상). 탭 = 요약·폐업률·업종(T-119). 탭은 링크(`?tab=`)
 */
export function DesktopPanel({ model }: { model: HomeModel }) {
  const { state } = model;
  return (
    <section aria-labelledby="panel-title" className={`${PANEL} hidden lg:block`}>
      <h2 id="panel-title" className={TYPE.sectionTitle}>
        {areaName(model)}
      </h2>
      <PinControl state={state} name={areaName(model)} />
      <nav aria-label="상세 탭" className="border-line mt-2 border-b">
        <ul className="flex gap-1">
          {(Object.keys(TAB_LABELS) as HomeTab[]).map((tab) => {
            const active = state.tab === tab;
            return (
              <li key={tab}>
                <Link
                  href={homeHref(state, { tab })}
                  aria-current={active ? "page" : undefined}
                  className={`min-h-touch -mb-px inline-flex items-center border-b-3 px-3 ${
                    active ? "border-signal font-bold" : "text-muted border-transparent"
                  }`}
                >
                  {TAB_LABELS[tab]}
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>
      {/* (T-141) 상세 안의 묶음은 줄로 나눈다 — 묶음 제목이 본문 크기라 여백만으로는 경계가 흐렸다 */}
      <div className="divide-line divide-y *:py-5 [&>*:first-child]:pt-4 [&>*:last-child]:pb-0">
        {state.tab === "summary" ? (
          <>
            <KeyNumbers model={model} />
            <Extras model={model} prefix="panel" />
          </>
        ) : state.tab === "area" ? (
          <Area model={model} prefix="panel" />
        ) : (
          <BizSection
            data={model.biz}
            state={state}
            areaName={areaName(model)}
            headingId="panel-biz"
          />
        )}
      </div>
    </section>
  );
}
