import { RateText } from "@/components/home/RateText";
import { formatCount, formatDate } from "@/lib/format";
import { TEXT, monthLabel, type CountBasis, type RegionItem } from "@/lib/regions";

/**
 * 핵심 숫자 4개 (docs/40 §4.1, 2026-12-02 사용자 결정): 3년 내 폐업률 / 지금 영업 중 /
 * 기준일 전 한 달 개업·폐업(신고 기준) / 기록 수. 모두 T-124 응답에서. 기간은 "지난달"이 아니라 데이터 기준일 기준
 */
export function HomeKeyNumbers({
  area,
  seoul,
  countBasis,
}: {
  area: RegionItem;
  /** 반올림 각주용 서울 값 (고른 곳이 서울이면 `null`) */
  seoul: RegionItem | null;
  countBasis: CountBasis | null;
}) {
  const counts = countBasis ? area.counts : null;
  const monthTitle = countBasis
    ? `${monthLabel(countBasis.month)} 개업·폐업(신고 기준)`
    : "기준일 전 한 달 개업·폐업(신고 기준)";
  return (
    <div>
      <dl className="grid grid-cols-2 gap-x-3 gap-y-1.5 leading-snug">
        <div>
          <dt className="text-muted text-xs">3년 내 폐업률</dt>
          <dd>
            <RateText closure={area.closure_rate} seoul={seoul?.closure_rate ?? null} compact />
          </dd>
        </div>
        <div>
          <dt className="text-muted text-xs">지금 영업 중</dt>
          <dd className="font-bold tabular-nums">
            {counts ? `${formatCount(counts.open_now)}곳` : TEXT.notYet}
          </dd>
        </div>
        <div>
          <dt className="text-muted text-xs">{monthTitle}</dt>
          <dd>
            {counts ? (
              <>
                <span className="text-sm font-bold tabular-nums">
                  개업 {formatCount(counts.opened_in_month)}곳 · 폐업{" "}
                  {formatCount(counts.closed_in_month)}곳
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
          <dt className="text-muted text-xs">기록 수</dt>
          <dd className="font-bold tabular-nums">
            {counts ? `${formatCount(counts.records)}건` : TEXT.notYet}
          </dd>
        </div>
      </dl>
      <p className="text-muted mt-1 text-xs">
        {countBasis ? `${formatDate(countBasis.data_as_of)} 데이터 기준` : `기준일 ${TEXT.notYet}`}
      </p>
    </div>
  );
}
