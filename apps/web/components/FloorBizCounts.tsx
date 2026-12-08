import { TYPE } from "@/components/ui";
import { formatCount } from "@/lib/format";
import type { PlaceRecord } from "@/lib/place";
import { otherStatusName } from "@/lib/timeline";

/** 처음 보여 줄 줄 수 (docs/40 §4.4, 2026-12-03 사용자 결정) */
export const BIZ_ROWS_SHOWN = 5;

export interface BizCount {
  name: string;
  total: number;
  open: number;
  suspended: number;
  closed: number;
  /** 등록취소·전출(T-111) 이름별 수, 이력 순서. 폐업으로 세지 않는다 */
  others: { label: string; count: number }[];
}

/**
 * 층 이력 응답의 기록을 업태로 묶어 센다 (docs/10 §7.6). 업태가 빈 기록은 줄이 없다.
 * 영업 중 = `open`, 휴업 = `suspended`, 폐업 = `closed`, 등록취소·전출 = 응답 `status_label`별(T-111 —
 * 연대기 그림의 요약 문장과 같은 구분).
 * 순서 = 기록 수 많은 순, 같으면 이름의 코드 포인트 순
 */
export function countByBiz(records: readonly PlaceRecord[]): BizCount[] {
  const byName = new Map<string, BizCount>();
  for (const record of records) {
    const name = record.biz_category;
    if (!name) continue;
    const row = byName.get(name) ?? {
      name,
      total: 0,
      open: 0,
      suspended: 0,
      closed: 0,
      others: [],
    };
    row.total += 1;
    const other = otherStatusName(record);
    if (record.status === "open") row.open += 1;
    else if (record.status === "suspended") row.suspended += 1;
    else if (other === null) row.closed += 1;
    else {
      const entry = row.others.find((o) => o.label === other);
      if (entry) entry.count += 1;
      else row.others.push({ label: other, count: 1 });
    }
    byName.set(name, row);
  }
  return [...byName.values()].sort((a, b) =>
    a.total !== b.total ? b.total - a.total : a.name < b.name ? -1 : a.name > b.name ? 1 : 0,
  );
}

/**
 * "이 층의 {업태} 기록 {n}건: 영업 중 {a}, 폐업 {b}" (휴업이 있으면 ", 휴업 {c}", 등록취소·전출이 있으면
 * 그 뒤에 ", {상태 이름} {n}") — 사실만 쓴다
 */
export function bizCountText(row: BizCount): string {
  const parts = [`영업 중 ${formatCount(row.open)}`, `폐업 ${formatCount(row.closed)}`];
  if (row.suspended > 0) parts.push(`휴업 ${formatCount(row.suspended)}`);
  for (const other of row.others) parts.push(`${other.label} ${formatCount(other.count)}`);
  return `이 층의 ${row.name} 기록 ${formatCount(row.total)}건: ${parts.join(", ")}`;
}

/** 층 페이지 같은 업태 기록 줄 (docs/40 §4.4, T-119). 처음 5줄, 나머지는 `<details>` — JS 없이 */
export function FloorBizCounts({ records }: { records: readonly PlaceRecord[] }) {
  const rows = countByBiz(records);
  if (rows.length === 0) return null;
  const shown = rows.slice(0, BIZ_ROWS_SHOWN);
  const rest = rows.slice(BIZ_ROWS_SHOWN);
  return (
    // (T-141) 층 화면 "이 층을 거쳐간 가게" 면 안의 묶음이라 h3. 목록 위 요약이라 chip 바탕으로 목록과 나눈다
    <section
      aria-labelledby="biz-counts-title"
      className="bg-chip mb-2 space-y-2 rounded-xl px-4 py-3"
    >
      <h3 id="biz-counts-title" className={TYPE.groupTitle}>
        업태별 기록
      </h3>
      <ul className="space-y-1 text-sm tabular-nums">
        {shown.map((row) => (
          <li key={row.name}>{bizCountText(row)}</li>
        ))}
      </ul>
      {rest.length > 0 ? (
        <details>
          <summary className="min-h-touch text-brand flex cursor-pointer items-center text-sm font-semibold">
            업태 {formatCount(rest.length)}개 더 보기
          </summary>
          <ul className="space-y-1 text-sm tabular-nums">
            {rest.map((row) => (
              <li key={row.name}>{bizCountText(row)}</li>
            ))}
          </ul>
        </details>
      ) : null}
    </section>
  );
}
