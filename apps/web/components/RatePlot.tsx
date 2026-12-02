import { formatCount, formatRate, formatRateRange } from "@/lib/format";

export type RateRow = {
  key: string;
  label: string;
  n: number;
  rate: string;
  ci: readonly [string, string];
};

/** 비율 → 가로 위치(CSS 퍼센트). 화면 배치용이고 숫자 표시는 `lib/format`이 한다 */
function position(value: string, max: number): string {
  return `${(Number(value) / max) * 100}%`;
}

/**
 * 3년 내 폐업률 점그래프 (docs/40 §4.9, T-109). 점 = 비율, 가로선 = Wilson 95% 신뢰구간,
 * 가로축은 0%부터. 막대는 쓰지 않는다. 숫자를 글자로 함께 적어 위치만으로 전하지 않는다
 */
/** 축 끝: 가장 큰 구간 상한을 10%p 단위로 올림. 여러 차트가 같은 축을 쓰도록 밖에서도 부른다 */
export function rateAxisMax(rows: readonly RateRow[]): number {
  const top = Math.max(0, ...rows.map((row) => Number(row.ci[1])));
  return Math.min(1, Math.ceil(top * 10) / 10) || 1;
}

export function RatePlot({
  label,
  rows,
  max = rateAxisMax(rows),
}: {
  label: string;
  rows: readonly RateRow[];
  max?: number;
}) {
  return (
    <div>
      <ul aria-label={label} className="space-y-1">
        {rows.map((row) => (
          <li
            key={row.key}
            className="grid grid-cols-[6.5rem_1fr] items-center gap-2 text-sm sm:grid-cols-[9rem_1fr_11rem]"
          >
            <span>{row.label}</span>
            <div className="bg-line/40 relative h-5" aria-hidden="true">
              {/* 구간이 좁아도 보이게 양 끝에 눈금을 둔다 */}
              <div
                data-mark="interval"
                className="border-brand-strong absolute top-1 h-3 min-w-px border-x-2"
                style={{
                  left: position(row.ci[0], max),
                  width: `calc(${position(row.ci[1], max)} - ${position(row.ci[0], max)})`,
                }}
              >
                <div className="bg-brand-strong absolute top-[5px] h-0.5 w-full" />
              </div>
              <div
                data-mark="point"
                className="bg-brand-strong ring-surface absolute top-1.5 h-2 w-2 -translate-x-1/2 rounded-full ring-2"
                style={{ left: position(row.rate, max) }}
              />
            </div>
            <span className="text-muted col-span-2 sm:col-span-1">
              {formatRate(row.rate)} ({formatRateRange(row.ci)}, {formatCount(row.n)}건)
            </span>
          </li>
        ))}
      </ul>
      <p className="text-muted mt-2 text-sm">
        점은 3년 내 폐업률, 선은 95% 신뢰구간이에요. 가로축은 0%에서 {formatRate(max.toFixed(4))}
        까지예요.
      </p>
    </div>
  );
}
