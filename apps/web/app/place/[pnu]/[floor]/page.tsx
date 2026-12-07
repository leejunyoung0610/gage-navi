import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { BaseRateCard } from "@/components/BaseRateCard";
import { CorrectionButton, CorrectionProvider } from "@/components/CorrectionSheet";
import { FloorBizCounts } from "@/components/FloorBizCounts";
import { FloorChronicle } from "@/components/FloorChronicle";
import { FloorKinds } from "@/components/FloorKinds";
import { FloorTimeline } from "@/components/FloorTimeline";
import { HelpfulPrompt } from "@/components/HelpfulPrompt";
import { PlaceNotices } from "@/components/PlaceNotices";
import { daysToMonths, formatCount, formatFloor, formatMonths } from "@/lib/format";
import { isIndexableFloor, pageRobots } from "@/lib/indexing";
import { baseRateBasis } from "@/lib/kinds";
import { fetchFloor, type FloorData } from "@/lib/place";
import { shareMetadata } from "@/lib/share";
import { FLOOR_INITIAL_COUNT, recentFirst } from "@/lib/timeline";

// ISR 1일 (docs/40 §2)
export const revalidate = 86400;

type Params = Promise<{ pnu: string; floor: string }>;

function floorLabel(floor: string): string | null {
  try {
    return formatFloor(floor);
  } catch {
    return null;
  }
}

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { pnu, floor } = await params;
  const result = await fetchFloor(pnu, floor);
  if (result.kind !== "ok") return { title: "층 가게 이력" };
  const where = `${result.data.jibun_label} ${floorLabel(result.data.floor) ?? ""}`.trim();
  // 설명에 평가적 표현·상호를 쓰지 않는다 (docs/40 §4.4-7·§12). 이미지는 층 페이지 공통
  const count = formatCount(result.data.summary.record_count);
  return {
    ...shareMetadata({
      title: `${where} 가게 이력`,
      // 기록 수에 식품 밖 업종도 들어 있어 "식품 업소"를 쓰지 않는다 (T-111)
      description: `${where}의 인허가 기록 ${count}건과 영업 기간이에요.`,
      image: "floor",
    }),
    // 기록(숨김 제외) 2건 이상인 층만 색인 허용 (docs/40 §9)
    robots: pageRobots(isIndexableFloor(result.data.summary.record_count)),
  };
}

export default async function FloorPage({ params }: { params: Params }) {
  const { pnu, floor } = await params;
  const result = await fetchFloor(pnu, floor);
  if (result.kind === "invalid") notFound();
  if (result.kind === "no_history") {
    return (
      <main className="max-w-page mx-auto px-4 py-8">
        <h1 className="text-xl font-bold">층 가게 이력</h1>
        <p className="mt-4">이 층에는 인허가 기록이 없어요.</p>
        <Link
          href={`/place/${pnu}`}
          className="min-h-touch mt-2 inline-flex items-center underline"
        >
          필지의 다른 층 보기
        </Link>
      </main>
    );
  }
  const { data, dataAsOf } = result;
  // 목록·정정 시트는 최근 순 (docs/40 §4.4-5·6, T-108)
  const recent = recentFirst(data.history);
  return (
    <CorrectionProvider pnu={data.pnu} floor={data.floor} records={recent} dataAsOf={dataAsOf}>
      <main className="max-w-page mx-auto space-y-6 px-4 py-8">
        <header>
          <h1 className="text-xl font-bold break-words">
            {data.jibun_label} {floorLabel(data.floor)}
          </h1>
          <Link
            href={`/place/${data.pnu}`}
            className="text-muted min-h-touch inline-flex items-center text-sm underline"
          >
            필지의 다른 층 보기
          </Link>
        </header>
        <SummaryChips data={data} />
        <div className="space-y-3">
          <FloorChronicle history={data.history} dataAsOf={dataAsOf} />
          <FloorKinds history={data.history} licenseKinds={data.license_kinds} />
        </div>
        {/* 기준율 그룹 기록이 없는 층은 카드 대신 숨김 문구 (docs/40 §4.4-3, T-111) */}
        <BaseRateCard
          baseRate={data.base_rate}
          basis={baseRateBasis(data.history, data.base_rate_kinds)}
        />
        <PlaceNotices notices={data.notices} pnu={data.pnu} />
        <FloorBizCounts records={data.history} />
        <section aria-labelledby="timeline-title" className="space-y-2">
          <h2 id="timeline-title" className="font-bold">
            이 층을 거쳐간 가게 <span className="text-muted text-sm font-normal">최근 순</span>
          </h2>
          <FloorTimeline
            history={recent}
            licenseKinds={data.license_kinds}
            initialCount={FLOOR_INITIAL_COUNT}
            hoGroups={data.ho_groups}
            dataAsOf={dataAsOf}
            label="층 이력"
          />
        </section>
        <HelpfulPrompt />
        <div className="space-y-2">
          <CorrectionButton />
        </div>
      </main>
    </CorrectionProvider>
  );
}

/** 요약 칩 (docs/40 §4.4-2) */
function SummaryChips({ data }: { data: FloorData }) {
  const { summary } = data;
  const median =
    summary.median_closed_tenure_days === null
      ? "폐업 업소 영업기간 중앙값 알 수 없음"
      : `폐업 업소 영업기간 중앙값 ${formatMonths(daysToMonths(summary.median_closed_tenure_days))}`;
  const chips = [
    `거쳐간 업소 ${formatCount(summary.records_since_2005)}곳(2005년 이후)`,
    median,
    `지금 영업 중 ${formatCount(summary.open_now_count)}곳`,
  ];
  return (
    <ul aria-label="요약" className="flex flex-wrap gap-2">
      {chips.map((chip) => (
        <li key={chip} className="bg-surface rounded-full px-3 py-1 text-sm">
          {chip}
        </li>
      ))}
    </ul>
  );
}
