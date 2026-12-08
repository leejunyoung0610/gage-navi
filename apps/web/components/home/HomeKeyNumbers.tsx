import { RateText } from "@/components/home/RateText";
import { formatCount, formatDate } from "@/lib/format";
import {
  TEXT,
  monthLabel,
  type ClosureRateBasis,
  type CountBasis,
  type RegionItem,
} from "@/lib/regions";

/**
 * 핵심 숫자 4개 (docs/40 §4.1, 2026-12-02 사용자 결정): 3년 내 폐업률 / 지금 영업 중 /
 * 기준일 전 한 달 개업·폐업(신고 기준) / 기록 수. 모두 T-124 응답에서. 기간은 "지난달"이 아니라 데이터 기준일 기준.
 * 폐업률은 모형 카드 값이라, 통계 계산이 실패해 앞 달 카드가 쓰이면(T-114 런북) 기록의 기준일과 다르다 —
 * 그때는 폐업률의 기준일을 따로 적는다(화면 전체 기준일로 덮지 않는다)
 */
export function HomeKeyNumbers({
  area,
  seoul,
  countBasis,
  rateBasis = null,
}: {
  area: RegionItem;
  /** 반올림 각주용 서울 값 (고른 곳이 서울이면 `null`) */
  seoul: RegionItem | null;
  countBasis: CountBasis | null;
  /** 폐업률의 근거(카드 기준일). 없으면 기록 기준일 한 줄만 쓴다 */
  rateBasis?: ClosureRateBasis | null;
}) {
  const split =
    countBasis !== null && rateBasis !== null && rateBasis.as_of !== countBasis.data_as_of;
  const counts = countBasis ? area.counts : null;
  const monthTitle = countBasis
    ? `${monthLabel(countBasis.month)} 개업·폐업(신고 기준)`
    : "기준일 전 한 달 개업·폐업(신고 기준)";
  return (
    <div>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 leading-snug lg:gap-y-4">
        <div>
          <dt className="text-muted text-xs lg:text-sm">3년 내 폐업률</dt>
          <dd className="lg:mt-0.5 lg:text-xl">
            <RateText closure={area.closure_rate} seoul={seoul?.closure_rate ?? null} compact />
          </dd>
        </div>
        <div>
          <dt className="text-muted text-xs lg:text-sm">지금 영업 중</dt>
          <dd className="font-bold tabular-nums lg:mt-0.5 lg:text-xl">
            {counts ? `${formatCount(counts.open_now)}곳` : TEXT.notYet}
          </dd>
        </div>
        <div>
          <dt className="text-muted text-xs lg:text-sm">{monthTitle}</dt>
          <dd className="lg:mt-0.5">
            {counts ? (
              <>
                {/* "개업 n곳"·"폐업 n곳" 안에서 꺾이지 않게 — "·"에서만 줄을 바꾼다(T-141) */}
                <span className="text-sm font-bold tabular-nums lg:text-base">
                  <span className="whitespace-nowrap">
                    개업 {formatCount(counts.opened_in_month)}곳
                  </span>{" "}
                  ·{" "}
                  <span className="whitespace-nowrap">
                    폐업 {formatCount(counts.closed_in_month)}곳
                  </span>
                </span>
                {counts.closed_bulk_excluded > 0 ? (
                  <span className="text-muted block text-xs">
                    폐업 처리 몰린 날 {formatCount(counts.closed_bulk_excluded)}곳 제외
                  </span>
                ) : null}
              </>
            ) : (
              <span className="font-bold">{TEXT.notYet}</span>
            )}
          </dd>
        </div>
        <div>
          <dt className="text-muted text-xs lg:text-sm">기록 수</dt>
          <dd className="font-bold tabular-nums lg:mt-0.5 lg:text-xl">
            {counts ? `${formatCount(counts.records)}건` : TEXT.notYet}
          </dd>
        </div>
      </dl>
      <p className="text-muted mt-1.5 text-xs lg:mt-3">
        {split && countBasis && rateBasis
          ? `3년 내 폐업률은 ${formatDate(rateBasis.as_of)} 데이터 기준, 나머지는 ${formatDate(countBasis.data_as_of)} 데이터 기준`
          : countBasis
            ? `${formatDate(countBasis.data_as_of)} 데이터 기준`
            : `기준일 ${TEXT.notYet}`}
      </p>
    </div>
  );
}
