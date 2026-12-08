"use client";

import { useMemo, useState } from "react";

import { GroupBadge } from "@/components/GroupMark";
import { formatCount } from "@/lib/format";
import { groupCount, kindMap, type KindGroup } from "@/lib/kinds";
import { hoMarks, type HoGroup, type HoMark, type LicenseKind } from "@/lib/place";
import { INITIAL_COUNT, recordPeriod, statusBadge, type TimelineRecord } from "@/lib/timeline";

export type { TimelineRecord } from "@/lib/timeline";

const TEXT = {
  bulk: "폐업 처리 몰린 날",
  stale: "같은 호수에 새 신고",
  staleNote:
    "같은 호수로 나중에 다른 가게가 영업 신고를 했어요. 이 가게의 폐업 신고가 늦어졌을 수 있어요.",
} as const;

function bulkNote(record: TimelineRecord): string | null {
  const detail = record.bulk_closure_detail;
  if (!record.bulk_closure || !detail) return null;
  // 해석("행정 일괄 정리")이 아니라 사실만 (ADR-020). 관할 이름·건수는 API 값만 쓴다
  const where = detail.jurisdiction_label ? `${detail.jurisdiction_label}에서 ` : "";
  return `이날 ${where}평소보다 훨씬 많은 폐업이 한꺼번에 처리됐어요(${formatCount(detail.closure_count)}건). 실제로 문을 닫은 날은 더 이를 수 있어요.`;
}

function Badge({ children }: { children: string }) {
  return (
    <span className="border-faint text-ink inline-flex items-center rounded-full border px-2 text-sm font-medium">
      {children}
    </span>
  );
}

function HoDots({ marks }: { marks: HoMark[] }) {
  return (
    <div className="mt-1.5 space-y-0.5">
      {marks.map((mark) => (
        <p key={mark.ho} className="text-muted flex items-center gap-1.5 text-sm" data-ho={mark.ho}>
          <span
            aria-hidden="true"
            data-testid="ho-dot"
            className="inline-block h-2.5 w-2.5 shrink-0 rounded-full"
            style={{ backgroundColor: mark.color }}
          />
          같은 호수({mark.ho}호)로 신고된 기록
        </p>
      ))}
    </div>
  );
}

/** "2011.03 – 2013.08" → 두 줄("2011.03 –" / "2013.08") — 시작·끝 연도가 같은 세로선. 글자는 그대로 */
function PeriodText({ text }: { text: string }) {
  const at = text.indexOf(" – ");
  if (at < 0) return <span className="block">{text}</span>;
  return (
    <>
      <span className="block">{text.slice(0, at)} –</span>{" "}
      <span className="block">{text.slice(at + 3)}</span>
    </>
  );
}

/**
 * 기록 한 줄 (T-141 — 이력서처럼 왼쪽 열에 기간, 오른쪽에 상호·업태·배지). 기간 열이 세로로 맞아
 * "언제"를 훑어 내려갈 수 있다. 읽는 순서는 상호 → 업태 → 기간 → 배지(docs/40 §4.4-5 항목 순서)이고
 * 기간은 격자로 왼쪽 열에 놓는다
 */
function Item({
  record,
  marks,
  kindLabel,
  group,
  dataAsOf,
}: {
  record: TimelineRecord;
  marks: HoMark[];
  kindLabel: string | null;
  /** 업종 그룹 배지 — 목록이 그룹 둘 이상에 걸칠 때만(docs/40 §4.4-5, T-111) */
  group: KindGroup | null;
  dataAsOf: string;
}) {
  const { text, length } = recordPeriod(record, dataAsOf);
  // 업태가 없으면 업종 화면 이름(서버 값, docs/40 §4.4-5 · T-132). 목록에 없는 종류면 비운다
  const category = record.biz_category ?? kindLabel;
  // 영업 중·휴업, 등록취소·전출은 응답 이름(T-111), 폐업은 배지 없음
  const badge = statusBadge(record);
  const bulk = bulkNote(record);
  return (
    <li className="border-line grid grid-cols-[5.5rem_minmax(0,1fr)] gap-x-4 border-t py-4 first:border-t-0 sm:grid-cols-[7rem_minmax(0,1fr)]">
      <p className="col-start-2 font-semibold">{record.name}</p>
      {(group || category) && (
        <p className="text-muted col-start-2 flex flex-wrap items-center gap-x-1.5 text-sm">
          {group && <GroupBadge group={group} />}
          {/* 화면 읽기 프로그램이 그룹 이름과 업태를 붙여 읽지 않게(플렉스라 보이는 간격은 같다) */}
          {group && category && " "}
          {category && <span>{category}</span>}
        </p>
      )}
      <p className="text-muted col-start-1 row-span-4 row-start-1 text-sm tabular-nums">
        <PeriodText text={text} />
        {length && (
          <span className="text-faint mt-0.5 block">
            <span className="sr-only"> · </span>
            {length}
          </span>
        )}
      </p>
      {(badge || record.bulk_closure || record.stale_suspect) && (
        <div className="col-start-2 mt-1.5 flex flex-wrap gap-1">
          {badge && <Badge>{badge}</Badge>}
          {record.bulk_closure && <Badge>{TEXT.bulk}</Badge>}
          {record.stale_suspect && <Badge>{TEXT.stale}</Badge>}
        </div>
      )}
      {(bulk || record.stale_suspect || marks.length > 0) && (
        <div className="col-start-2">
          {bulk && <p className="text-muted mt-1.5 text-sm">{bulk}</p>}
          {record.stale_suspect && <p className="text-muted mt-1.5 text-sm">{TEXT.staleNote}</p>}
          {marks.length > 0 && <HoDots marks={marks} />}
        </div>
      )}
    </li>
  );
}

/**
 * 세로 타임라인, 받은 순서대로 (docs/40 §4.4-5, §4.3 — 층 페이지는 최근 순으로 정렬해 넘긴다).
 * 처음 `initialCount`건만 그리고 나머지는 "전체 보기". 같은 호수 그룹 색은 전체 목록 기준이라 펼쳐도 같다.
 * 기록별 정정 버튼은 없다 — 정정 시트에서 기록을 고른다(T-108)
 */
export function FloorTimeline({
  history,
  licenseKinds,
  hoGroups = [],
  dataAsOf,
  label,
  initialCount = INITIAL_COUNT,
}: {
  history: readonly TimelineRecord[];
  /**
   * 응답의 `license_kinds`(docs/30 §2, T-132). 기록의 `license_type` 코드로 화면 이름을 찾는다.
   * 이 필드가 생기기 전 응답이 캐시(1일)에 남아 있으면 없다 — 그때는 업종 이름만 비운다
   */
  licenseKinds: readonly LicenseKind[] | undefined;
  hoGroups?: readonly HoGroup[];
  dataAsOf: string;
  label: string;
  initialCount?: number;
}) {
  const [expanded, setExpanded] = useState(false);
  const marks = useMemo(() => hoMarks(hoGroups), [hoGroups]);
  const kinds = useMemo(() => kindMap(licenseKinds), [licenseKinds]);
  // 그룹 배지는 전체 목록이 그룹 둘 이상에 걸칠 때만 — 펼쳐도 바뀌지 않는다
  const showGroups = useMemo(() => groupCount(history, licenseKinds) >= 2, [history, licenseKinds]);
  const shown = expanded ? history : history.slice(0, initialCount);
  return (
    <div>
      <ol aria-label={label}>
        {shown.map((record) => (
          <Item
            key={record.record_id}
            record={record}
            marks={marks.get(record.record_id) ?? []}
            kindLabel={kinds.get(record.license_type)?.label ?? null}
            group={showGroups ? (kinds.get(record.license_type)?.group ?? null) : null}
            dataAsOf={dataAsOf}
          />
        ))}
      </ol>
      {!expanded && history.length > initialCount && (
        <button
          type="button"
          className="border-line text-brand hover:border-brand-hover min-h-touch mt-2 w-full rounded-lg border px-3 font-semibold"
          onClick={() => setExpanded(true)}
        >
          전체 보기({formatCount(history.length)}건)
        </button>
      )}
    </div>
  );
}
