/**
 * 층 연대기 그림 (docs/40 §4.4-2, T-108). 서버 컴포넌트 — 브라우저 JS를 더하지 않는다.
 * 위치는 비율(%)로, 글자 크기는 화면 폭과 상관없이 같다. 색만으로 구분하지 않도록
 * 영업 중은 화살표, 폐업은 끝 선(얇은 줄에서는 더 얇은 막대), 휴업은 점선 테두리, 몰린 날은 ▼.
 */
import { TYPE } from "@/components/ui";
import { buildChronicle, laneSize, type ChronicleBar } from "@/lib/chronicle";
import { formatCount } from "@/lib/format";
import type { TimelineRecord } from "@/lib/timeline";

const TOP = 30; // "지금" 글자와 ▼ 자리
const AXIS = 24; // 연도 글자 자리
const HATCH = "repeating-linear-gradient(135deg, #d4d4d4 0 2px, transparent 2px 6px)";

// 막대는 SVG 경로 몇 개로 그린다(기록이 수천 건인 층에서 요소 수·페이지 크기를 줄인다 — docs/40 §11).
// 가로는 0~1000 단위를 그림 폭에 늘려 맞추고(preserveAspectRatio="none"), 세로는 px 그대로다.
// 선은 vector-effect로 늘어나지 않게 한다. 영업 중 화살표만 HTML로 그린다(늘리면 모양이 찌그러진다)
const UNITS = 1000;
const MIN_WIDTH = 3; // 단위. 360px 폭에서 약 1px
const pct = (value: number) => `${(value * 100).toFixed(2)}%`;
const unit = (value: number) => Number((value * UNITS).toFixed(1));

/** 한 줄 막대 사각형 `M x y h w v h h -w z` */
function rect(bar: ChronicleBar, y: number, height: number): string {
  const x = unit(bar.from);
  const w = Math.max(MIN_WIDTH, Number((unit(bar.to) - x - 1).toFixed(1)));
  return `M${x} ${y}h${w}v${height}h-${w}z`;
}

function Bars({
  bars,
  height,
  gap,
  thin,
  plotHeight,
}: {
  bars: readonly ChronicleBar[];
  height: number;
  gap: number;
  thin: boolean;
  plotHeight: number;
}) {
  const paths = { open: [] as string[], suspended: [] as string[], closed: [] as string[] };
  const ends: string[] = [];
  for (const bar of bars) {
    const y = bar.lane * (height + gap);
    if (bar.kind === "closed" && thin) {
      // 얇은 줄에서는 끝 선 대신 영업 중보다 얇은 막대로 구분한다
      paths.closed.push(rect(bar, y + Math.floor(height / 4), Math.max(1, Math.ceil(height / 2))));
      continue;
    }
    paths[bar.kind].push(rect(bar, y, height));
    if (bar.kind === "closed") ends.push(`M${unit(bar.to)} ${y}v${height}`);
  }
  return (
    <svg
      aria-hidden="true"
      className="absolute inset-x-0 w-full overflow-visible"
      style={{ top: TOP, height: plotHeight }}
      viewBox={`0 0 ${UNITS} ${plotHeight}`}
      preserveAspectRatio="none"
    >
      <path data-kind="closed" d={paths.closed.join("")} fill="var(--color-closed)" />
      <path data-kind="open" d={paths.open.join("")} fill="var(--color-brand)" />
      <path
        data-kind="suspended"
        d={paths.suspended.join("")}
        fill="#fff"
        stroke="var(--color-brand)"
        strokeDasharray="3 2"
        vectorEffect="non-scaling-stroke"
      />
      {ends.length > 0 && (
        <path
          data-testid="chronicle-end"
          d={ends.join("")}
          stroke="var(--color-ink)"
          strokeWidth={2}
          vectorEffect="non-scaling-stroke"
        />
      )}
    </svg>
  );
}

/**
 * 휴업 항목은 휴업 기록이 있을 때만 — 원천 데이터의 영업상태는 영업·폐업 두 값뿐이다(data/README).
 * 끝 선 항목에는 그림에 있는 등록취소·전출 이름을 폐업 뒤에 붙인다(T-111)
 */
function Legend({ suspended, ended }: { suspended: boolean; ended: string }) {
  const sample = "relative inline-block h-3 w-6 shrink-0 rounded-sm";
  return (
    <ul aria-hidden="true" className="text-muted mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm">
      <li className="flex items-center gap-1.5">
        <span className={`${sample} bg-brand mr-1.5`}>
          <span
            className="bg-brand absolute top-0 left-full h-3 w-1.5"
            style={{ clipPath: "polygon(0 0, 100% 50%, 0 100%)" }}
          />
        </span>
        영업 중(화살표)
      </li>
      <li className="flex items-center gap-1.5">
        <span className={`${sample} bg-closed border-ink border-r-2`} />
        {ended}(끝 선)
      </li>
      {suspended && (
        <li className="flex items-center gap-1.5">
          <span className={`${sample} border-brand border border-dashed bg-raised`} />
          휴업(점선)
        </li>
      )}
      <li className="flex items-center gap-1.5">
        <span className="text-bulk text-xs">▼</span>
        폐업 처리 몰린 날
      </li>
      <li className="flex items-center gap-1.5">
        <span className={sample} style={{ background: HATCH }} />빈 기간
      </li>
    </ul>
  );
}

export function FloorChronicle({
  history,
  dataAsOf,
}: {
  history: readonly TimelineRecord[];
  dataAsOf: string;
}) {
  const chart = buildChronicle(history, dataAsOf);
  if (chart === null) return null;
  const { height, gap, thin } = laneSize(chart.laneCount);
  const plotHeight = chart.laneCount * (height + gap) - gap;
  const summary =
    `기록 ${formatCount(chart.bars.length)}건의 영업 기간 그림이에요. ` +
    `영업 중 ${formatCount(chart.counts.open)}건, ` +
    (chart.counts.suspended > 0 ? `휴업 ${formatCount(chart.counts.suspended)}건, ` : "") +
    `폐업 ${formatCount(chart.counts.closed)}건, ` +
    chart.others.map((o) => `${o.label} ${formatCount(o.count)}건, `).join("") +
    `폐업 처리 몰린 날 ${formatCount(chart.bulkDays.length)}일.`;
  const ended = ["폐업", ...chart.others.map((o) => o.label)].join("·");
  return (
    <section aria-labelledby="chronicle-title">
      <h2 id="chronicle-title" className={TYPE.sectionTitle}>
        연도별 영업 기간
      </h2>
      <p className={`${TYPE.lead} mt-1`}>
        막대 하나가 기록 하나예요. 기간이 겹치면 줄을 나눠 그렸어요.
      </p>
      <div
        role="img"
        aria-label={summary}
        data-testid="floor-chronicle"
        className="relative mt-5 tabular-nums"
        style={{ height: TOP + plotHeight + AXIS }}
      >
        {/* 그림 영역: 왼쪽은 첫 연도 글자 반, 오른쪽은 영업 중 화살표 자리를 남긴다 */}
        <div className="absolute inset-y-0 right-4 left-4">
          {chart.gaps.map((g) => (
            <span
              key={`gap-${g.from}`}
              data-testid="chronicle-gap"
              className="absolute"
              style={{
                left: pct(g.from),
                width: pct(g.to - g.from),
                top: TOP - 4,
                height: plotHeight + 4,
                background: HATCH,
              }}
            />
          ))}
          {chart.ticks.map((t) => (
            <span key={t.year}>
              <span
                className="bg-line absolute w-px"
                style={{ left: pct(t.at), top: TOP - 4, height: plotHeight + 4 }}
              />
              <span
                className="text-muted absolute -translate-x-1/2 text-xs"
                style={{ left: pct(t.at), top: TOP + plotHeight + 4 }}
              >
                {t.year}
              </span>
            </span>
          ))}
          <Bars bars={chart.bars} height={height} gap={gap} thin={thin} plotHeight={plotHeight} />
          {!thin &&
            chart.bars
              .filter((bar) => bar.kind === "open")
              .map((bar) => (
                <span
                  key={bar.recordId}
                  data-testid="chronicle-arrow"
                  className="bg-brand absolute"
                  style={{
                    left: pct(bar.to),
                    top: TOP + bar.lane * (height + gap),
                    width: height / 2,
                    height,
                    clipPath: "polygon(0 0, 100% 50%, 0 100%)",
                  }}
                />
              ))}
          {chart.bulkDays.map((d) => (
            <span key={d.date} data-testid="chronicle-bulk">
              <span
                className="border-bulk absolute border-l border-dotted"
                style={{ left: pct(d.at), top: TOP - 6, height: plotHeight + 6 }}
              />
              <span
                className="text-bulk absolute -translate-x-1/2 text-xs leading-none"
                style={{ left: pct(d.at), top: TOP - 16 }}
              >
                ▼
              </span>
            </span>
          ))}
          <span
            className="border-ink absolute right-0 border-r border-dashed"
            style={{ top: TOP - 14, height: plotHeight + 14 }}
          />
          <span className="text-ink absolute top-0 right-1 text-xs">지금</span>
        </div>
      </div>
      <Legend suspended={chart.counts.suspended > 0} ended={ended} />
      {chart.undated > 0 && (
        <p className="text-muted mt-1 text-sm">
          날짜를 알 수 없는 기록 {formatCount(chart.undated)}건은 그림에 없어요.
        </p>
      )}
    </section>
  );
}
