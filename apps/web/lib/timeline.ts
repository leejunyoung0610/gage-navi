/**
 * 타임라인·연대기 그림·정정 시트가 함께 쓰는 기록 표시 규칙 (docs/40 §4.4-2·5·6).
 * 같은 기록이 세 곳에서 같은 기간 글자를 갖도록 한곳에 둔다.
 */
import { formatMonths, formatYearMonth, monthsBetween } from "@/lib/format";
import type { PlaceRecord } from "@/lib/place";

/**
 * 처음 그릴 건수 (docs/40 §4.4-5). 나머지는 "전체 보기"로 그린다. 데이터는 다 받는다.
 * 필지 페이지 층 미상 기록 20건(T-033), 층 페이지 5건(T-108 — 전체 흐름은 연대기 그림에 있다).
 * 서버 페이지가 쓰므로 클라이언트 컴포넌트 파일이 아니라 여기에 둔다
 */
export const INITIAL_COUNT = 20;
export const FLOOR_INITIAL_COUNT = 5;

/** 층 이력(`FloorRecord`)과 층 미상 기록(`PlaceRecord`, `stale_suspect` 없음)을 함께 받는다 */
export type TimelineRecord = PlaceRecord & { stale_suspect?: boolean };

/** 배지를 다는 상태. 이 상태이고 폐업일이 없으면 끝을 "지금"(`data_as_of`)으로 본다 */
export const STATUS_BADGES: Readonly<Record<string, string>> = {
  open: "영업 중",
  suspended: "휴업",
};

/** `status_label`이 없는 등록취소·전출류(`other`) 기록의 이름 (docs/40 §4.4-2 — 지금 API는 늘 이름을 준다) */
export const OTHER_STATUS_FALLBACK = "그 밖의 상태";

/**
 * 상태 배지 글자 (docs/40 §4.4-5): 영업 중·휴업, 등록취소·전출은 응답 `status_label`(T-111 — 웹이 이름을
 * 정하지 않는다), 폐업은 배지 없음
 */
export function statusBadge(
  record: Pick<TimelineRecord, "status" | "status_label">,
): string | null {
  return STATUS_BADGES[record.status] ?? record.status_label ?? null;
}

/**
 * 영업 중·휴업·폐업 밖 상태(등록취소·전출, `other`)의 이름. 그런 상태가 아니면 `null`.
 * 연대기 범례·요약 문장과 업태별 줄이 폐업과 따로 센다(docs/40 §4.4, T-111)
 */
export function otherStatusName(
  record: Pick<TimelineRecord, "status" | "status_label">,
): string | null {
  if (record.status === "closed" || record.status in STATUS_BADGES) return null;
  return record.status_label ?? OTHER_STATUS_FALLBACK;
}

/** 기간의 끝 날짜: `closed_on`, 없으면 영업 중·휴업은 기준일, 그 밖은 `null`(날짜 미상) */
export function recordEnd(record: TimelineRecord, dataAsOf: string): string | null {
  if (record.closed_on !== null) return record.closed_on;
  return record.status in STATUS_BADGES ? dataAsOf : null;
}

/** 기간 `2011.03 – 2013.08`과 기간 길이 `2년 5개월` (docs/40 §4.4-5) */
export function recordPeriod(
  record: TimelineRecord,
  dataAsOf: string,
): { text: string; length: string | null } {
  if (record.opened_on === null) return { text: "개업일 미상", length: null };
  const end = recordEnd(record, dataAsOf);
  const endText =
    record.closed_on !== null
      ? formatYearMonth(record.closed_on)
      : end === null
        ? "날짜 미상"
        : "지금";
  const length = end === null ? null : formatMonths(monthsBetween(record.opened_on, end));
  return { text: `${formatYearMonth(record.opened_on)} – ${endText}`, length };
}

/**
 * 최근 순 (docs/40 §4.4-5, T-108): `opened_on` 내림차순, 개업일 미상은 맨 뒤, 같은 날은 응답 순서.
 * 날짜는 `YYYY-MM-DD`라 문자열 비교가 날짜 비교와 같다
 */
export function recentFirst<T extends TimelineRecord>(history: readonly T[]): T[] {
  return history
    .map((record, index) => ({ record, index }))
    .sort((a, b) => {
      const x = a.record.opened_on;
      const y = b.record.opened_on;
      if (x === y) return a.index - b.index;
      if (x === null) return 1;
      if (y === null) return -1;
      return x < y ? 1 : -1;
    })
    .map(({ record }) => record);
}

export interface CorrectionChoice {
  recordId: number;
  label: string;
}

/** 정정 시트의 "어느 기록인가요?" 항목: 목록과 같은 순서로 "{상호} · {기간}" (docs/40 §4.4-6) */
export function correctionChoices(
  history: readonly TimelineRecord[],
  dataAsOf: string,
): CorrectionChoice[] {
  return history.map((record) => ({
    recordId: record.record_id,
    label: `${record.name} · ${recordPeriod(record, dataAsOf).text}`,
  }));
}
