import Link from "next/link";

import { formatCount, formatDate } from "@/lib/format";
import type { Coverage } from "@/lib/home";

const NOT_YET = "아직 계산하지 않았어요";

/**
 * 홈의 데이터 규모·기준일 (docs/40 §4.1). 두 숫자 모두 이력에 보이는 기록 기준(docs/30 `coverage`).
 * 필지 수가 가게 수로 읽히지 않게 "건물(필지)" 단위를 붙인다
 */
export function HomeCoverage({
  coverage,
  headingId = "home-coverage",
}: {
  coverage: Coverage | null;
  /** 같은 화면에 두 번 그릴 때(모바일 시트·데스크톱 패널) 겹치지 않는 id */
  headingId?: string;
}) {
  return (
    <section
      aria-labelledby={headingId}
      className="border-line bg-surface rounded-xl border px-4 py-3"
    >
      <h2 id={headingId} className="sr-only">
        데이터 규모
      </h2>
      <dl className="grid grid-cols-2 gap-x-3 gap-y-1">
        <div>
          <dt className="text-muted text-sm">인허가 기록</dt>
          <dd className="text-xl font-bold tabular-nums">
            {coverage ? `${formatCount(coverage.record_count)}건` : NOT_YET}
          </dd>
        </div>
        <div>
          <dt className="text-muted text-sm">건물(필지)</dt>
          <dd className="text-xl font-bold tabular-nums">
            {coverage ? `${formatCount(coverage.parcel_count)}곳` : NOT_YET}
          </dd>
        </div>
      </dl>
      <p className="text-muted mt-2 text-sm">
        서울 일반음식점·휴게음식점·제과점영업 ·{" "}
        <span className="whitespace-nowrap">
          {coverage ? `${formatDate(coverage.data_as_of)} 기준` : `기준일 ${NOT_YET}`}
        </span>{" "}
        ·{" "}
        <Link href="/methodology" className="min-h-touch inline-flex items-center underline">
          계산 방법
        </Link>
      </p>
    </section>
  );
}
