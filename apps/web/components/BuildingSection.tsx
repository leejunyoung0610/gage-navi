import Link from "next/link";

import { buildingSection, TEXT, type FloorItem, type SectionRow } from "@/lib/building";
import type { LicenseKind } from "@/lib/place";

/**
 * 건물 단면 (필지 페이지 층 목록, docs/40 §13.2, T-133). 서버 컴포넌트 — JS 없음.
 *
 * 목록 하나(`ol`)에 위층 → 지하층 순으로 줄을 쌓는다. 기록이 있는 층은 줄 전체가 그 층 페이지 링크라
 * Tab으로 층마다 옮겨 다닌다. 영업 중 기록이 있는 층은 이름 옆에 채운 네모(불 켜진 창)를 두고, 같은 뜻을
 * 글자("지금 영업 중 {n}곳" / "지금 영업 중 기록 없음")로도 쓴다(§1-5).
 * 지상·지하 구분선은 그림이라 화면 읽기 프로그램에는 숨기고, 층 이름("지하 1층")이 같은 뜻을 전한다
 */
export function BuildingSection({
  pnu,
  floors,
  licenseKinds,
}: {
  pnu: string;
  floors: readonly FloorItem[];
  /** 응답의 `license_kinds`(docs/30 §2). 예전 응답(캐시 1일)이면 없다 — 업종 이름만 비운다 */
  licenseKinds: readonly LicenseKind[] | undefined;
}) {
  if (floors.length === 0) return null;
  const { rows, groundIndex, omitted } = buildingSection(floors, licenseKinds);
  return (
    <section aria-labelledby="floors-title" className="space-y-3">
      <div>
        <h2 id="floors-title" className="font-bold">
          {TEXT.title}
        </h2>
        <p className="text-muted text-sm">{TEXT.lead}</p>
        {/* 목록을 읽기 전에 알도록 위에 둔다 */}
        {omitted && <p className="text-muted text-sm">{TEXT.omitted}</p>}
      </div>
      <ol
        aria-label={TEXT.listLabel}
        data-testid="building-section"
        className="border-line divide-line divide-y overflow-hidden rounded-lg border"
      >
        {rows.map((row, index) => (
          <li key={row.key} className={row.basement ? "bg-surface" : "bg-raised"}>
            {index === groundIndex && <Ground />}
            {row.kind === "floor" ? <FloorRow pnu={pnu} row={row} /> : <EmptyRow row={row} />}
          </li>
        ))}
      </ol>
    </section>
  );
}

// 줄마다 같은 열: 층 이름(창문 네모 + 이름) · 내용 · (넓은 화면) 기록 수·폐업 연도 · 화살표
const COLUMNS =
  "grid grid-cols-[3.75rem_minmax(0,1fr)_0.75rem] gap-x-2 px-3 sm:grid-cols-[6rem_minmax(0,1fr)_auto_0.75rem] sm:gap-x-4 sm:px-4";
const PAD = "px-3 sm:px-4";

/** 지상과 지하 사이 땅 선 — 건물 단면도의 지면. 그림이라 화면 읽기 프로그램에는 숨긴다 */
function Ground() {
  return (
    <div aria-hidden="true" data-testid="ground-line" className="text-muted text-xs">
      <p className={`bg-raised pt-1.5 pb-1 ${PAD}`}>{TEXT.above} ↑</p>
      <p className={`border-ink border-t-[3px] pt-1 pb-0.5 ${PAD}`}>{TEXT.below} ↓</p>
    </div>
  );
}

const WINDOW = "mt-[0.4375rem] inline-block h-2.5 w-2.5 shrink-0";

/**
 * 창문 네모: 영업 중 기록이 있는 층만 채운 네모(불 켜진 창), 없으면 빈 자리. 테두리만 있는 네모는
 * 체크 상자로 읽힐 수 있어 쓰지 않는다. 기록 없는 층 줄도 자리만 두어 층 이름이 한 세로선에 맞는다
 */
function Window({ open }: { open: boolean | null }) {
  return (
    <span
      aria-hidden="true"
      data-open={open === null ? undefined : String(open)}
      className={open ? `${WINDOW} bg-brand` : WINDOW}
    />
  );
}

function FloorRow({ pnu, row }: { pnu: string; row: Extract<SectionRow, { kind: "floor" }> }) {
  const { line } = row;
  return (
    <Link
      href={`/place/${pnu}/${row.floor}`}
      className={`${COLUMNS} min-h-touch hover:bg-chip active:bg-chip items-start gap-y-0.5 py-3`}
    >
      <span className="row-span-2 flex items-start gap-1.5">
        <Window open={line.open} />
        <span className="text-xl leading-tight font-bold">{line.name}</span>
      </span>{" "}
      <span className="col-start-2 row-start-1 min-w-0">
        <span className={`block ${line.open ? "font-semibold" : "text-muted"}`}>{line.now}</span>
        {line.kinds && (
          <>
            {" "}
            <span className="block text-sm break-words">{line.kinds}</span>
          </>
        )}
      </span>{" "}
      {/* 좁은 화면은 내용 아래 한 줄("기록 n건 · 최근 폐업 …"), 넓은 화면은 오른쪽 열에 두 줄 */}
      <span className="text-muted col-start-2 row-start-2 flex flex-wrap gap-x-1.5 text-sm tabular-nums sm:col-start-3 sm:row-span-2 sm:row-start-1 sm:block sm:text-right">
        <span className="whitespace-nowrap sm:block">{line.records}</span>
        {line.lastClosed && (
          <>
            {" "}
            <span className="whitespace-nowrap sm:block">
              <span className="sm:hidden">· </span>
              {line.lastClosed}
            </span>
          </>
        )}
      </span>
      <span
        aria-hidden="true"
        className="text-muted col-start-3 row-span-2 row-start-1 self-center text-xl sm:col-start-4"
      >
        ›
      </span>
    </Link>
  );
}

function EmptyRow({ row }: { row: Extract<SectionRow, { kind: "empty" }> }) {
  return (
    <p className={`${COLUMNS} text-faint items-baseline py-2 text-sm`}>
      <span className="flex items-start gap-1.5">
        <Window open={null} />
        <span className="font-semibold">{row.name}</span>
      </span>{" "}
      <span>{TEXT.empty}</span>
    </p>
  );
}
