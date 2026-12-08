/**
 * 구별 지표 화면 (docs/40 §4.1 "T-121에서 정한 것", docs/10 §7.5, docs/30 `GET /stats/regions`).
 *
 * - 지역 등록표(ADR-032): 지역 단위·격자 칸 배치를 한 곳에 둔다. 다른 시도는 등록표에 줄을 더한다
 * - 화면 숫자는 모두 응답에서 만든다. 구 이름·코드를 판정에 쓰지 않는다(반올림 각주도 표시값 비교로)
 */
import type { components } from "@/lib/api/types";
import { formatCount, formatRate, formatRateCi, formatSnapshotLabel } from "@/lib/format";

type Schemas = components["schemas"];
export type RegionsData = Schemas["RegionsData"];
export type RegionItem = Schemas["RegionItem"];
export type ClosureRate = Schemas["ClosureRate"];
export type ClosureRateBasis = Schemas["ClosureRateBasis"];
export type CountBasis = Schemas["CountBasis"];
export type Band = NonNullable<ClosureRate["band"]>;

/** 격자 칸 자리 `[열, 행]` (0부터). 통계가 아니라 그림 자료 — 대략의 실제 위치 */
type Tile = readonly [number, number];

export interface RegionLevel {
  /** API 쿼리 (docs/30) */
  level: string;
  parent: string;
  /** 격자 열 수 */
  columns: number;
  tiles: Readonly<Record<string, Tile>>;
}

/**
 * 지역 등록표 (ADR-032). 서울 자치구 25곳의 격자 칸 배치(docs/40 §4.1 — 구 경계 데이터를 쓰지 않는다).
 * 코드는 PNU 앞 5자리(docs/10 §7.5)
 */
export const REGION_LEVELS = {
  seoulSigungu: {
    level: "sigungu",
    parent: "11",
    columns: 6,
    tiles: {
      "11305": [3, 0], // 강북구
      "11320": [4, 0], // 도봉구
      "11350": [5, 0], // 노원구
      "11380": [1, 1], // 은평구
      "11410": [2, 1], // 서대문구
      "11110": [3, 1], // 종로구
      "11290": [4, 1], // 성북구
      "11260": [5, 1], // 중랑구
      "11500": [0, 2], // 강서구
      "11440": [1, 2], // 마포구
      "11140": [2, 2], // 중구
      "11230": [3, 2], // 동대문구
      "11470": [0, 3], // 양천구
      "11560": [1, 3], // 영등포구
      "11170": [2, 3], // 용산구
      "11200": [3, 3], // 성동구
      "11215": [4, 3], // 광진구
      "11740": [5, 3], // 강동구
      "11530": [0, 4], // 구로구
      "11590": [1, 4], // 동작구
      "11650": [2, 4], // 서초구
      "11680": [3, 4], // 강남구
      "11710": [4, 4], // 송파구
      "11545": [0, 5], // 금천구
      "11620": [1, 5], // 관악구
    },
  },
} as const satisfies Record<string, RegionLevel>;

/** 홈이 쓰는 지역 단위 */
export const HOME_REGION_LEVEL: RegionLevel = REGION_LEVELS.seoulSigungu;

/**
 * 응답의 구를 격자 칸에 놓는다. 등록표에 없는 구는 맨 아래 줄 다음부터 차례로 놓는다(표에는 늘 있다).
 * 응답 순서(`code` 오름차순)를 바꾸지 않는다 — 폐업률 순으로 줄 세우지 않는다(ADR-005)
 */
export function placeTiles(
  regions: readonly RegionItem[],
  level: RegionLevel = HOME_REGION_LEVEL,
): { item: RegionItem; column: number; row: number }[] {
  const lastRow = Math.max(-1, ...Object.values(level.tiles).map(([, row]) => row));
  let extra = 0;
  return regions.map((item) => {
    const tile = level.tiles[item.code];
    if (tile) return { item, column: tile[0], row: tile[1] };
    const index = extra++;
    return {
      item,
      column: index % level.columns,
      row: lastRow + 1 + Math.floor(index / level.columns),
    };
  });
}

/** 색 구간 글자와 칸 색 (docs/10 §7.5 범례, docs/40 §4.1 — map-1/2/3 = 낮음/비슷함/높음) */
export const BAND_TEXT: Record<Band, { label: string; short: string; tile: string }> = {
  // (T-141) 낮음 → 높음으로 진해진다. 밝은 두 칸은 ink 글자, 진한 칸은 흰 글자(대비는 lib/tokens.ts 목록)
  lower: { label: "서울보다 낮음", short: "낮음", tile: "bg-map-1 text-ink border-map-1" },
  similar: { label: "서울과 비슷함", short: "비슷함", tile: "bg-map-2 text-ink border-map-2" },
  higher: { label: "서울보다 높음", short: "높음", tile: "bg-map-3 text-raised border-map-3" },
};
export const BANDS: readonly Band[] = ["lower", "similar", "higher"];

/** 색 없는 칸 (표본이 적어요·아직 계산하지 않았어요) */
export const NO_BAND_TILE = "bg-raised text-ink border-line";

export const TEXT = {
  insufficient: "표본이 적어요",
  notYet: "아직 계산하지 않았어요",
  roundingNote: "반올림 전 값으로 비교했어요",
  legendNote: "신뢰구간 기준, 표본이 커서 작은 차이도 구별될 수 있어요",
  limitNote:
    "업종이나 층 구성 차이를 맞추지 않은 단순 비율이라, 구 자체의 영향으로 볼 수는 없어요.",
  reference: "참고 통계예요. 그 자리에 열 가게의 앞날을 예측하지 않아요.",
  seoul: "서울 전체",
} as const;

/** 지도 칸의 짧은 이름: 끝의 "구"를 뗀다("중구"처럼 두 글자는 그대로) */
export function shortName(name: string): string {
  return name.length > 2 && name.endsWith("구") ? name.slice(0, -1) : name;
}

/** 폐업률 한 값의 글자. 값이 없으면 상태 글자 */
export type RateText =
  | { kind: "ok"; rate: string; ci: string; band: Band | null }
  | { kind: "insufficient" }
  | { kind: "notYet" };

export function rateText(closure: ClosureRate | null): RateText {
  if (closure === null) return { kind: "notYet" };
  if (closure.status === "insufficient_sample") return { kind: "insufficient" };
  if (closure.rate === null || closure.ci === null) return { kind: "notYet" };
  return {
    kind: "ok",
    rate: formatRate(closure.rate),
    ci: formatRateCi(closure.ci),
    band: closure.band,
  };
}

/**
 * 반올림 각주가 필요한가 (docs/40 §4.1). 판정은 반올림 전 값으로 했지만(docs/10 §7.5), 화면에 보이는
 * 구간 경계가 서울 값과 같게 보이면 판정과 어긋나 보인다 — `lower`의 상한, `higher`의 하한을 표시
 * 문자열로 서울 값과 비교한다. 구 이름·코드를 보지 않는다
 */
export function needsRoundingNote(area: ClosureRate | null, seoul: ClosureRate | null): boolean {
  if (!area || !seoul || seoul.rate === null || area.ci === null) return false;
  const seoulShown = formatRate(seoul.rate);
  if (area.band === "lower") return formatRate(area.ci[1]) === seoulShown;
  if (area.band === "higher") return formatRate(area.ci[0]) === seoulShown;
  return false;
}

/** 지도 칸 `aria-label` — 구간 이름은 늘 비율과 함께 (docs/40 §4.1) */
export function tileLabel(item: RegionItem): string {
  const text = rateText(item.closure_rate);
  if (text.kind === "insufficient") return `${item.name}, 3년 내 폐업률 ${TEXT.insufficient}`;
  if (text.kind === "notYet") return `${item.name}, 3년 내 폐업률 ${TEXT.notYet}`;
  const band = text.band ? `, ${BAND_TEXT[text.band].label}` : "";
  return `${item.name}, 3년 내 폐업률 ${text.rate}${band}`;
}

/** 층 규모 문구로 바꿀 수 있는 키 */
const SCALE_KEYS = ["single", "small", "large"] as const;
export type ScaleKey = (typeof SCALE_KEYS)[number];
export function isScaleKey(value: string): value is ScaleKey {
  return (SCALE_KEYS as readonly string[]).includes(value);
}

/** 한 달 창 `"2026-09"` → `2026년 9월` (docs/10 §7.5 — 응답의 달을 그대로) */
export function monthLabel(month: string): string {
  return formatSnapshotLabel(month);
}

/** 올렸을 때 미리보기 한 칸 (T-125). 서버가 응답에서 만든 글자만 — 조각은 숫자를 만들지 않는다 */
export interface TilePreview {
  code: string;
  lines: string[];
}

/**
 * 미리보기 글자 (docs/40 §4.1 "T-125에서 정한 것"): 구 이름, 3년 내 폐업률·신뢰구간, 구간 이름(서울 기준),
 * 지금 영업 중·기록 수. 모두 응답 값이고 §6 형식이다
 */
export function previewsOf(regions: readonly RegionItem[]): TilePreview[] {
  return regions.map((item) => {
    const text = rateText(item.closure_rate);
    const lines = [item.name];
    if (text.kind === "ok") {
      lines.push(`3년 내 폐업률 ${text.rate} ${text.ci}`);
      if (text.band) lines.push(BAND_TEXT[text.band].label);
    } else {
      lines.push(`3년 내 폐업률 ${text.kind === "insufficient" ? TEXT.insufficient : TEXT.notYet}`);
    }
    if (item.counts) {
      lines.push(
        `지금 영업 중 ${formatCount(item.counts.open_now)}곳 · 기록 ${formatCount(item.counts.records)}건`,
      );
    }
    return { code: item.code, lines };
  });
}
