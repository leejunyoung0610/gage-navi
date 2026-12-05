/**
 * 건물 단면 (필지 페이지 층 목록, docs/40 §13.2, T-133). 화면에 그릴 줄과 줄마다의 글자를 만드는 순수 함수.
 *
 * - 위층 → 지하층 순으로 쌓는다(옥탑이 맨 위). 지상과 지하 사이에 구분선
 * - 기록이 있는 층은 그 층 페이지로 가는 줄, 사이의 기록 없는 층은 이어진 층끼리 한 줄로 묶는다(링크 아님)
 * - 채워 그릴 층이 `FILL_MAX_FLOORS`를 넘는 건물은 기록이 있는 층만 그리고 생략했다고 쓴다
 * - 모든 값은 글자로 쓴다(색만으로 전하지 않는다, §1-5). 업종 이름은 응답 `license_kinds`에서만 찾는다(ADR-033)
 */
import type { components } from "@/lib/api/types";
import { formatCount, formatFloor, formatFloorRange, formatYear } from "@/lib/format";
import type { LicenseKind } from "@/lib/place";

export type FloorItem = components["schemas"]["FloorCountItem"];

/** 지상 1층부터 가장 높은 층까지 + 지하 1층부터 가장 깊은 층까지가 이 수 이하면 기록 없는 층도 채워 그린다 */
export const FILL_MAX_FLOORS = 20;
/** 한 줄에 쓰는 영업 중 업종 이름 수. 넘으면 "외 {k}개 업종" */
export const MAX_KIND_LABELS = 3;

export const TEXT = {
  title: "층별 가게 이력",
  lead: "층을 누르면 그 층을 거쳐 간 가게와 영업 기간을 볼 수 있어요.",
  listLabel: "층 목록(위층부터)",
  noOpen: "지금 영업 중 기록 없음",
  empty: "기록 없음",
  omitted: "기록이 없는 층은 생략했어요.",
  above: "지상",
  below: "지하",
} as const;

export interface FloorLine {
  /** 층 이름 `1층`·`지하 1층`·`옥탑` */
  name: string;
  /** 영업 중 기록이 있는가 — 글자(`now`)와 모양 표시를 함께 쓴다 */
  open: boolean;
  /** `지금 영업 중 {n}곳` / `지금 영업 중 기록 없음` */
  now: string;
  /** 영업 중 기록의 업종 이름(서버 값) `일반음식점, 휴게음식점`. 없거나 이름을 모르면 `null` */
  kinds: string | null;
  /** `기록 {n}건` */
  records: string;
  /** `최근 폐업 {연도}년`. 폐업일이 있는 폐업 기록이 없으면 `null` */
  lastClosed: string | null;
}

export type SectionRow =
  | { kind: "floor"; key: string; floor: string; basement: boolean; line: FloorLine }
  | { kind: "empty"; key: string; basement: boolean; name: string };

export interface BuildingSection {
  rows: SectionRow[];
  /** 지상 줄과 지하 줄이 모두 있으면 첫 지하 줄의 위치(그 위에 구분선), 아니면 `null` */
  groundIndex: number | null;
  /** 기록 없는 층을 그리지 않았는가(층이 많은 건물) */
  omitted: boolean;
}

type Level = { side: "roof" } | { side: "above" | "below"; n: number };

function levelOf(floor: string): Level {
  if (floor === "RF") return { side: "roof" };
  const basement = /^B([1-9])$/.exec(floor);
  if (basement) return { side: "below", n: Number(basement[1]) };
  if (/^[1-9]\d?$/.test(floor)) return { side: "above", n: Number(floor) };
  throw new RangeError(`층 값이 아니에요: ${floor}`);
}

/** 영업 중 업종 이름: 응답 순서(등록표 순서) 그대로, 이름을 모르는 코드는 뺀다(코드를 보여 주지 않는다) */
function kindNames(
  codes: readonly string[] | undefined,
  licenseKinds: readonly LicenseKind[] | undefined,
): string | null {
  const labels = new Map((licenseKinds ?? []).map((kind) => [kind.code, kind.label]));
  const names = (codes ?? []).flatMap((code) => labels.get(code) ?? []);
  if (names.length === 0) return null;
  const shown = names.slice(0, MAX_KIND_LABELS).join(", ");
  const rest = names.length - MAX_KIND_LABELS;
  return rest > 0 ? `${shown} 외 ${formatCount(rest)}개 업종` : shown;
}

/**
 * 층 한 줄의 글자 (docs/40 §13.2). `open_now_license_types`·`last_closed_on`이 없는 예전 응답(캐시 1일)이면
 * 업종 이름과 폐업 연도만 비운다
 */
export function floorLine(
  floor: FloorItem,
  licenseKinds: readonly LicenseKind[] | undefined,
): FloorLine {
  const open = floor.open_now_count > 0;
  const lastClosed = floor.last_closed_on ?? null;
  return {
    name: formatFloor(floor.floor),
    open,
    now: open ? `지금 영업 중 ${formatCount(floor.open_now_count)}곳` : TEXT.noOpen,
    kinds: open ? kindNames(floor.open_now_license_types, licenseKinds) : null,
    records: `기록 ${formatCount(floor.record_count)}건`,
    lastClosed: lastClosed === null ? null : `최근 폐업 ${formatYear(lastClosed)}`,
  };
}

/** 한쪽(지상 또는 지하) 줄: 위에서 아래로. `fill`이면 사이의 기록 없는 층을 이어진 것끼리 한 줄로 */
function sideRows(
  side: "above" | "below",
  items: ReadonlyMap<number, FloorItem>,
  fill: boolean,
  licenseKinds: readonly LicenseKind[] | undefined,
): SectionRow[] {
  const basement = side === "below";
  const floorValue = (n: number) => (basement ? `B${n}` : String(n));
  // 지상은 높은 층부터(n 내림차순), 지하는 얕은 층부터(n 오름차순)
  const levels = [...items.keys()].sort((a, b) => (basement ? a - b : b - a));
  if (!fill) {
    return levels.map((n) => {
      const item = items.get(n)!;
      return floorRow(item, basement, licenseKinds);
    });
  }
  const deepest = Math.max(0, ...levels);
  const order = Array.from({ length: deepest }, (_, i) => (basement ? i + 1 : deepest - i));
  const rows: SectionRow[] = [];
  let run: number[] = [];
  const flush = () => {
    if (run.length === 0) return;
    const first = floorValue(run[0]!);
    const last = floorValue(run[run.length - 1]!);
    rows.push({
      kind: "empty",
      key: `empty-${first}-${last}`,
      basement,
      name: formatFloorRange(first, last),
    });
    run = [];
  };
  for (const n of order) {
    const item = items.get(n);
    if (item === undefined) {
      run.push(n);
      continue;
    }
    flush();
    rows.push(floorRow(item, basement, licenseKinds));
  }
  flush();
  return rows;
}

function floorRow(
  item: FloorItem,
  basement: boolean,
  licenseKinds: readonly LicenseKind[] | undefined,
): SectionRow {
  return {
    kind: "floor",
    key: item.floor,
    floor: item.floor,
    basement,
    line: floorLine(item, licenseKinds),
  };
}

/**
 * 필지 응답의 `floors`(아래층 → 위층, docs/30 §2)로 건물 단면을 만든다.
 * 옥탑(`RF`)은 맨 위에 두고, 옥탑과 가장 높은 층 사이는 채우지 않는다(건물 층수를 모른다)
 */
export function buildingSection(
  floors: readonly FloorItem[],
  licenseKinds: readonly LicenseKind[] | undefined,
): BuildingSection {
  const above = new Map<number, FloorItem>();
  const below = new Map<number, FloorItem>();
  let roof: FloorItem | undefined;
  for (const item of floors) {
    const level = levelOf(item.floor);
    if (level.side === "roof") roof = item;
    else (level.side === "above" ? above : below).set(level.n, item);
  }
  const height = Math.max(0, ...above.keys());
  const depth = Math.max(0, ...below.keys());
  const fill = height + depth <= FILL_MAX_FLOORS;
  const top: SectionRow[] = [
    ...(roof ? [floorRow(roof, false, licenseKinds)] : []),
    ...sideRows("above", above, fill, licenseKinds),
  ];
  const bottom = sideRows("below", below, fill, licenseKinds);
  const omitted = !fill && above.size + below.size < height + depth;
  return {
    rows: [...top, ...bottom],
    groundIndex: top.length > 0 && bottom.length > 0 ? top.length : null,
    omitted,
  };
}
