import Link from "next/link";

import { PANEL, TYPE } from "@/components/ui";
import { buildingSection, TEXT, type FloorItem, type SectionRow } from "@/lib/building";
import type { LicenseKind } from "@/lib/place";

/**
 * 건물 단면 (필지 페이지 층 목록, docs/40 §13.2, T-133). 서버 컴포넌트 — JS 없음.
 *
 * 목록 하나(`ol`)에 위층 → 지하층 순으로 줄을 쌓는다. 기록이 있는 층은 줄 전체가 그 층 페이지 링크라
 * Tab으로 층마다 옮겨 다닌다. 영업 중 기록이 있는 층은 이름 옆에 채운 네모(불 켜진 창)를 두고, 같은 뜻을
 * 글자("지금 영업 중 {n}곳" / "지금 영업 중 기록 없음")로도 쓴다(§1-5).
 * 지상·지하 구분선은 그림이라 화면 읽기 프로그램에는 숨기고, 층 이름("지하 1층")이 같은 뜻을 전한다.
 *
 * (T-141) 건물 입구의 층별 안내판처럼 진초록 판에 흰 글자로 그린다 — 이 화면의 할 일(층 고르기)이라 화면에서
 * 가장 진한 것 하나로 둔다. 불 켜진 창(영업 중)은 라임, 땅 선도 라임(표시에만 — 글자 색으로 쓰지 않는다).
 * 지하 줄은 더 어두운 `ink` 바탕. 글자 쌍(흰 글자·`on-brand-muted` × `brand`·`ink`)은 lib/tokens.ts 대비 목록에 있다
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
    <section aria-labelledby="floors-title" className={PANEL}>
      <div className="mb-4">
        <h2 id="floors-title" className={TYPE.sectionTitle}>
          {TEXT.title}
        </h2>
        <p className={`${TYPE.lead} mt-1`}>{TEXT.lead}</p>
        {/* 목록을 읽기 전에 알도록 위에 둔다 */}
        {omitted && <p className={`${TYPE.lead} mt-1`}>{TEXT.omitted}</p>}
      </div>
      <ol
        aria-label={TEXT.listLabel}
        data-testid="building-section"
        className="bg-brand text-raised divide-on-brand-muted/25 -mx-2 divide-y overflow-hidden rounded-xl sm:mx-0"
      >
        {rows.map((row, index) => (
          <li key={row.key} className={row.basement ? "bg-ink" : "bg-brand"}>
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
    <div aria-hidden="true" data-testid="ground-line" className="text-on-brand-muted text-xs">
      <p className={`bg-brand pt-1.5 pb-1 ${PAD}`}>{TEXT.above} ↑</p>
      <p className={`border-signal border-t-[3px] pt-1 pb-0.5 ${PAD}`}>{TEXT.below} ↓</p>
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
      className={open ? `${WINDOW} bg-signal` : WINDOW}
    />
  );
}

function FloorRow({ pnu, row }: { pnu: string; row: Extract<SectionRow, { kind: "floor" }> }) {
  const { line } = row;
  return (
    <Link
      href={`/place/${pnu}/${row.floor}`}
      className={`${COLUMNS} min-h-touch focus-visible:outline-signal items-start gap-y-0.5 py-3.5 focus-visible:-outline-offset-4 ${
        row.basement ? "hover:bg-brand active:bg-brand" : "hover:bg-ink active:bg-ink"
      }`}
    >
      <span className="row-span-2 flex items-start gap-1.5">
        <Window open={line.open} />
        <span className="text-xl leading-tight font-bold">{line.name}</span>
      </span>{" "}
      <span className="col-start-2 row-start-1 min-w-0">
        <span className={`block ${line.open ? "font-semibold" : "text-on-brand-muted"}`}>
          {line.now}
        </span>
        {line.kinds && (
          <>
            {" "}
            <span className="text-on-brand-muted block text-sm break-words">{line.kinds}</span>
          </>
        )}
      </span>{" "}
      {/* 좁은 화면은 내용 아래 한 줄("기록 n건 · 최근 폐업 …"), 넓은 화면은 오른쪽 열에 두 줄 */}
      <span className="text-on-brand-muted col-start-2 row-start-2 flex flex-wrap gap-x-1.5 text-sm tabular-nums sm:col-start-3 sm:row-span-2 sm:row-start-1 sm:block sm:text-right">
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
        className="text-on-brand-muted col-start-3 row-span-2 row-start-1 self-center text-xl sm:col-start-4"
      >
        ›
      </span>
    </Link>
  );
}

function EmptyRow({ row }: { row: Extract<SectionRow, { kind: "empty" }> }) {
  return (
    <p className={`${COLUMNS} text-on-brand-muted items-baseline py-2 text-sm`}>
      <span className="flex items-start gap-1.5">
        <Window open={null} />
        <span className="font-semibold">{row.name}</span>
      </span>{" "}
      <span>{TEXT.empty}</span>
    </p>
  );
}
