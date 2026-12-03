import { SCALE_LABELS } from "@/components/BaseRateCard";
import { RateText } from "@/components/home/RateText";
import { formatCount, formatDate } from "@/lib/format";
import { TEXT, isScaleKey, type ClosureRateBasis, type RegionItem } from "@/lib/regions";

/** 뺀 층 규모 문구 (응답 `excluded_floor_scales` → §4.4-3 문구) */
function excludedText(scales: readonly string[]): string | null {
  if (scales.length === 0) return null;
  return scales.map((scale) => (isScaleKey(scale) ? SCALE_LABELS[scale] : scale)).join(", ");
}

/**
 * 폐업률 탭: 고른 구(없으면 서울 전체)의 3년 내 폐업률 상세 (docs/40 §4.1). 값·구간·각주는 `RateText`,
 * 서울과 견줄 값, 코호트 기간과 뺀 층 규모(ADR-004 근거), 참고 통계 문장(ADR-005)
 */
export function AreaDetail({
  area,
  seoul,
  basis,
  headingId,
}: {
  area: RegionItem;
  /** 고른 곳이 서울이면 `null` */
  seoul: RegionItem | null;
  basis: ClosureRateBasis | null;
  headingId: string;
}) {
  const name = seoul ? area.name : TEXT.seoul;
  const closure = area.closure_rate;
  const excluded = basis ? excludedText(basis.excluded_floor_scales) : null;
  return (
    <section aria-labelledby={headingId} className="space-y-2">
      <h2 id={headingId} className="font-bold">
        {name}의 3년 내 폐업률
      </h2>
      <p>
        <RateText closure={closure} seoul={seoul?.closure_rate ?? null} size="large" />
      </p>
      {seoul ? (
        <p className="text-sm">
          서울 <RateText closure={seoul.closure_rate} seoul={null} />
        </p>
      ) : null}
      {closure ? (
        <p className="text-muted text-sm">
          대상 {formatCount(closure.n)}건
          {closure.status === "insufficient_sample" && basis
            ? ` — ${formatCount(basis.min_n)}건 미만이라 값을 보여 드리지 않아요`
            : ""}
        </p>
      ) : null}
      {basis ? (
        <p className="text-sm">
          {formatDate(basis.cohort_from)}~{formatDate(basis.cohort_to)}에 문을 연 가게 중 3년 안에
          폐업 신고한 비율이에요.
          {excluded ? ` ${excluded} 기록은 뺐어요.` : ""} {formatDate(basis.as_of)} 데이터
          기준이에요.
        </p>
      ) : null}
      <p className="text-sm">{TEXT.reference}</p>
    </section>
  );
}
