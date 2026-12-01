import type { Metadata } from "next";
import Link from "next/link";
import { connection } from "next/server";

import { HomeAddressSearch } from "@/components/HomeAddressSearch";
import { HomeCoverage } from "@/components/HomeCoverage";
import { EXAMPLE_PLACE, fetchCoverage } from "@/lib/home";
import { pageRobots } from "@/lib/indexing";
import { HOME_DESCRIPTION, shareMetadata } from "@/lib/share";

// 홈은 색인 허용 범위 (docs/40 §9). 공유 미리보기 (docs/40 §12)
export const metadata: Metadata = {
  ...shareMetadata({ title: null, description: HOME_DESCRIPTION, image: "home" }),
  robots: pageRobots(true),
};

/** 볼 수 있는 것 3가지 (docs/40 §4.1, 2026-12-01 사용자 확인) */
const FEATURES = [
  {
    icon: "history",
    title: "거쳐 간 가게와 영업 기간",
    body: "층마다 어떤 업소가 언제 열고 닫았는지, 지금 영업 중인 곳은 어디인지 보여 드려요.",
  },
  {
    icon: "rate",
    title: "비슷한 자리의 3년 내 폐업률",
    body: "과거 폐업 횟수가 같은 자리들의 참고 통계와 신뢰구간이에요. 이 자리의 앞날을 예측하지 않아요.",
  },
  {
    icon: "limits",
    title: "데이터의 한계",
    body: "폐업 처리가 몰린 날, 늦어졌을 수 있는 폐업 신고, 층을 알 수 없는 기록을 따로 알려 드려요.",
  },
] as const;

function FeatureIcon({ kind }: { kind: (typeof FEATURES)[number]["icon"] }) {
  return (
    <svg
      width="22"
      height="22"
      viewBox="0 0 22 22"
      aria-hidden="true"
      className="text-brand mt-1 flex-none"
    >
      {kind === "history" && (
        <g fill="currentColor">
          <rect x="2" y="4" width="10" height="4" rx="2" />
          <rect x="8" y="10" width="12" height="4" rx="2" opacity=".55" />
          <rect x="4" y="16" width="7" height="4" rx="2" opacity=".3" />
        </g>
      )}
      {kind === "rate" && (
        <g fill="currentColor">
          <rect x="3" y="11" width="4" height="8" opacity=".45" />
          <rect x="9" y="7" width="4" height="12" opacity=".7" />
          <rect x="15" y="3" width="4" height="16" />
        </g>
      )}
      {kind === "limits" && (
        <g fill="currentColor">
          <circle cx="11" cy="11" r="8.5" fill="none" stroke="currentColor" strokeWidth="2" />
          <rect x="10" y="9.5" width="2" height="6" />
          <rect x="10" y="6" width="2" height="2" />
        </g>
      )}
    </svg>
  );
}

/**
 * 홈 `/` (docs/40 §4.1, T-107). 데이터 규모를 API에서 읽으므로 요청 때 렌더하고,
 * API 응답만 1일 캐시한다(`fetchCoverage`, docs/40 §2)
 */
export default async function HomePage() {
  await connection();
  const coverage = await fetchCoverage();
  return (
    <main className="max-w-page mx-auto px-4 py-8">
      <h1 className="text-[1.625rem] leading-snug font-bold tracking-tight">
        계약하기 전에,
        <br />
        <span className="text-brand-strong">그 자리를 거쳐 간 가게들</span>을 보세요
      </h1>
      <p className="text-muted mt-3">{HOME_DESCRIPTION}</p>
      <div className="mt-5">
        <HomeAddressSearch />
      </div>

      <Link
        href={EXAMPLE_PLACE.href}
        className="mt-5 block rounded-xl border border-teal-200 bg-teal-50 px-4 py-3 hover:border-teal-400"
      >
        <span className="text-brand-strong block text-sm font-semibold">예시 자리 보기</span>
        <span className="mt-0.5 flex items-center justify-between text-lg font-bold">
          {EXAMPLE_PLACE.label}
          <span aria-hidden="true">→</span>
        </span>
        <span className="text-muted block text-sm">실제 데이터로 만든 화면이에요</span>
      </Link>

      <section aria-labelledby="home-features" className="mt-8">
        <h2 id="home-features" className="text-lg font-bold">
          이 자리에서 볼 수 있는 것
        </h2>
        <ul className="mt-3 space-y-3">
          {FEATURES.map((item) => (
            <li key={item.icon} className="flex gap-3">
              <FeatureIcon kind={item.icon} />
              <div>
                <p className="font-semibold">{item.title}</p>
                <p className="text-muted text-[0.9375rem]">{item.body}</p>
              </div>
            </li>
          ))}
        </ul>
      </section>

      <div className="mt-8">
        <HomeCoverage coverage={coverage} />
      </div>
    </main>
  );
}
