import { SCALE_LABELS, bucketLabel } from "@/components/BaseRateCard";
import { formatDate, formatRate, formatRateCi, formatSnapshotLabel } from "@/lib/format";
import type { FloorScaleOut, HomeCard } from "@/lib/home";
import { MIN_DISPLAY_N } from "@/lib/methodology";
import { TEXT } from "@/lib/regions";

const SCALES = ["single", "small", "large"] as const;

export const NOT_CONFIRMED = "검증 기준을 통과하지 못해 보여 주지 않아요";

/**
 * 기준율 구역 (docs/40 §4.1, 2026-12-02 사용자 결정). 서울 전체 `4+`가 아니라 층 화면 카드와 같은
 * 층 규모별 공식 값(`model_card.by_floor_scale`). `holds = false`인 규모는 숫자 없이 안내 문구 —
 * 어느 규모인지는 응답의 `holds`로만 정한다
 */
export function FloorScaleRates({
  byFloorScale,
  data,
  headingId,
}: {
  byFloorScale: FloorScaleOut | null;
  data: HomeCard["data"];
  headingId: string;
}) {
  return (
    <section aria-labelledby={headingId} className="space-y-2">
      <h2 id={headingId} className="font-bold">
        층 규모별 3년 내 폐업률
      </h2>
      {byFloorScale === null ? (
        <p>{TEXT.notYet}</p>
      ) : (
        <>
          <p className="text-sm">
            층 화면의 기준율 카드와 같은 서울 전체 값이에요. 그 층에서 앞서 문을 닫은 가게 수(과거
            폐업 횟수)별로 나눴어요.
          </p>
          {SCALES.map((scale) => {
            const result = byFloorScale[scale];
            if (!result.holds) {
              return (
                <p key={scale} className="text-sm" data-scale={scale}>
                  <span className="font-semibold">{SCALE_LABELS[scale]}</span>: {NOT_CONFIRMED}
                </p>
              );
            }
            return (
              <div key={scale} data-scale={scale}>
                <h3 className="text-sm font-semibold">{SCALE_LABELS[scale]}</h3>
                <ul className="text-sm">
                  {result.buckets.map((bucket) => (
                    <li key={bucket.bucket}>
                      과거 폐업 {bucketLabel(bucket.bucket)}{" "}
                      {bucket.n < MIN_DISPLAY_N ? (
                        <span className="font-semibold">{TEXT.insufficient}</span>
                      ) : (
                        <>
                          <span className="font-bold tabular-nums">{formatRate(bucket.rate)}</span>{" "}
                          <span className="text-muted whitespace-nowrap">
                            {formatRateCi(bucket.ci)}
                          </span>
                        </>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
          {data ? (
            <p className="text-muted text-xs">
              {formatSnapshotLabel(data.snapshot_label)} 데이터 · {formatDate(data.as_of)} 기준
            </p>
          ) : null}
          <p className="text-sm">{TEXT.reference}</p>
        </>
      )}
    </section>
  );
}
