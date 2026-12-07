/**
 * 층 연대기 그림의 배치 (docs/40 §4.4-2, T-108). 층 이력 응답을 그대로 쓰고 새 집계를 하지 않는다.
 * 위치는 축 위의 비율(0~1)이다 — 화면 폭과 상관없이 같은 배치가 된다.
 */
import { otherStatusName, recordEnd, type TimelineRecord } from "@/lib/timeline";

export type BarKind = "open" | "suspended" | "closed";

export interface ChronicleBar {
  recordId: number;
  kind: BarKind;
  bulk: boolean;
  lane: number;
  from: number;
  to: number;
}

export interface Chronicle {
  bars: ChronicleBar[];
  laneCount: number;
  ticks: { year: number; at: number }[];
  bulkDays: { date: string; at: number }[];
  gaps: { from: number; to: number }[];
  /** 개업일 미상이거나 끝이 날짜 미상이라 그리지 않은 기록 수 */
  undated: number;
  /** 그린 막대의 상태별 수. `closed`는 폐업(`status = 'closed'`)만이다 */
  counts: Record<BarKind, number>;
  /**
   * 폐업 모양으로 그렸지만 폐업이 아닌 상태(등록취소·전출 — T-111)의 이름별 수, 이력 순서.
   * 이름은 응답 `status_label`이다(docs/40 §4.4-2)
   */
  others: { label: string; count: number }[];
}

/** 빈 기간으로 그리는 최소 길이(일) */
export const MIN_GAP_DAYS = 31;
/** 줄이 이보다 많으면 그림 높이(약 240px)에 맞춰 줄을 얇게 */
const ROOMY_LANES = 12;
const COMPACT_HEIGHT = 240;

const DAY_MS = 86_400_000;
const ISO_DATE = /^(\d{4})-(\d{2})-(\d{2})$/;

/** `YYYY-MM-DD` → 1970-01-01부터 날 수 */
function dayNumber(value: string): number {
  const match = ISO_DATE.exec(value);
  if (!match) throw new RangeError(`YYYY-MM-DD 날짜가 아니에요: ${value}`);
  const [year, month, day] = match.slice(1).map(Number) as [number, number, number];
  return Date.UTC(year, month - 1, day) / DAY_MS;
}

const yearStart = (year: number) => Date.UTC(year, 0, 1) / DAY_MS;

function barKind(status: string): BarKind {
  if (status === "open") return "open";
  if (status === "suspended") return "suspended";
  return "closed";
}

export function buildChronicle(
  history: readonly TimelineRecord[],
  dataAsOf: string,
): Chronicle | null {
  const now = dayNumber(dataAsOf);
  const dated: { record: TimelineRecord; start: number; end: number }[] = [];
  for (const record of history) {
    const endDate = recordEnd(record, dataAsOf);
    if (record.opened_on === null || endDate === null) continue;
    const start = Math.min(dayNumber(record.opened_on), now);
    // 폐업일이 개업일보다 이른 원자료는 길이 0으로 그린다
    const end = Math.min(Math.max(dayNumber(endDate), start), now);
    dated.push({ record, start, end });
  }
  if (dated.length === 0) return null;

  // 개업일 순(같으면 응답 순서)으로 앞 줄부터 채운다. 끝난 날과 같은 날 시작하면 같은 줄
  const order = dated.map((item, index) => ({ ...item, index }));
  order.sort((a, b) => a.start - b.start || a.index - b.index);
  const laneEnds: number[] = [];
  const lanes = new Map<number, number>();
  for (const item of order) {
    let lane = laneEnds.findIndex((end) => end <= item.start);
    if (lane < 0) {
      lane = laneEnds.length;
      laneEnds.push(item.end);
    } else {
      laneEnds[lane] = item.end;
    }
    lanes.set(item.index, lane);
  }

  // 축: 첫 개업 연도를 눈금 단위로 내린 해 ~ 기준일
  const firstYear = new Date(order[0]!.start * DAY_MS).getUTCFullYear();
  const nowYear = new Date(now * DAY_MS).getUTCFullYear();
  const step = nowYear - Math.floor(firstYear / 5) * 5 <= 35 ? 5 : 10;
  const startYear = Math.floor(firstYear / step) * step;
  const axisStart = yearStart(startYear);
  const span = Math.max(now - axisStart, 1);
  const at = (day: number) => (day - axisStart) / span;

  const ticks: Chronicle["ticks"] = [];
  for (let year = startYear; yearStart(year) <= now; year += step) {
    ticks.push({ year, at: at(yearStart(year)) });
  }

  const counts: Record<BarKind, number> = { open: 0, suspended: 0, closed: 0 };
  const others = new Map<string, number>();
  const bars = dated.map(({ record, start, end }, index) => {
    const kind = barKind(record.status);
    const other = otherStatusName(record);
    if (other === null) counts[kind] += 1;
    else others.set(other, (others.get(other) ?? 0) + 1);
    return {
      recordId: record.record_id,
      kind,
      bulk: record.bulk_closure,
      lane: lanes.get(index) ?? 0,
      from: at(start),
      to: at(end),
    };
  });

  const bulkDates = [
    ...new Set(
      dated
        .filter(({ record }) => record.bulk_closure && record.closed_on !== null)
        .map(({ record }) => record.closed_on as string),
    ),
  ].sort();
  const bulkDays = bulkDates.map((date) => ({ date, at: at(Math.min(dayNumber(date), now)) }));

  // 빈 기간: 첫 개업일부터 기준일까지 어느 막대에도 덮이지 않은 MIN_GAP_DAYS일 이상 구간
  const gaps: Chronicle["gaps"] = [];
  let covered = order[0]!.start;
  for (const { start, end } of order) {
    if (start - covered >= MIN_GAP_DAYS) gaps.push({ from: at(covered), to: at(start) });
    covered = Math.max(covered, end);
  }
  if (now - covered >= MIN_GAP_DAYS) gaps.push({ from: at(covered), to: 1 });

  return {
    bars,
    laneCount: laneEnds.length,
    ticks,
    bulkDays,
    gaps,
    undated: history.length - dated.length,
    counts,
    others: [...others].map(([label, count]) => ({ label, count })),
  };
}

/** 줄 높이·간격(px). 줄이 많으면 얇게 하고, 화살표·끝 선을 못 그릴 만큼 얇으면 `thin` */
export function laneSize(laneCount: number): { height: number; gap: number; thin: boolean } {
  if (laneCount <= ROOMY_LANES) return { height: 16, gap: 6, thin: false };
  const height = Math.max(2, Math.floor(COMPACT_HEIGHT / laneCount) - 1);
  return { height, gap: 1, thin: height < 10 };
}
