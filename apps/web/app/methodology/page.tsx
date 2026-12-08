import type { Metadata } from "next";
import { connection } from "next/server";

import { Methodology } from "@/components/Methodology";
import { OUTSIDE_PANEL, PAGE_MAIN, TYPE } from "@/components/ui";
import { pageRobots } from "@/lib/indexing";
import { fetchModelCard } from "@/lib/methodology";

export const metadata: Metadata = {
  title: "데이터와 계산 방법",
  description: "가게내비가 쓰는 데이터, 정의, 통계 결과와 한계예요.",
  robots: pageRobots(true), // 색인 허용 범위 (docs/40 §9)
};

/**
 * 방법론 `/methodology` (docs/40 §4.9, T-034). 빌드 때 API를 부르지 않도록 요청 때 렌더하고,
 * API 응답만 1일 캐시한다(`fetchModelCard`, docs/40 §2)
 */
export default async function MethodologyPage() {
  await connection();
  const data = await fetchModelCard();
  return (
    <main className={PAGE_MAIN}>
      <header className={`${OUTSIDE_PANEL} pt-3 pb-1`}>
        <h1 className={TYPE.pageTitle}>데이터와 계산 방법</h1>
        <p className="text-muted mt-2">
          가게내비가 어떤 데이터로 무엇을 어떻게 셌는지, 그리고 무엇을 알 수 없는지 적었어요.
        </p>
      </header>
      <Methodology data={data} />
    </main>
  );
}
