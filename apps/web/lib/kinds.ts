/**
 * 업종(인허가 종류)·업종 그룹을 화면 글자로 바꾸는 순수 함수 (docs/40 §4.4·§13.3·§13.6, T-111).
 *
 * 이름·그룹·모양은 응답 값(`license_kinds`, `base_rate_kinds`, `coverage.license_kinds` — docs/30)만 쓴다.
 * 웹에 업종 코드·이름 상수를 두지 않는다(ADR-033, `tests/unit/license-kinds.test.ts`). 기록과 업종은
 * 기록의 `license_type` 코드와 응답 항목의 `code`로만 잇는다.
 */
import { formatCount } from "@/lib/format";
import type { LicenseKind, PlaceRecord } from "@/lib/place";

export type KindGroup = LicenseKind["group"];
export type GroupShape = KindGroup["shape"];

/** 응답의 업종 목록 → 코드로 찾는 표. 이 필드가 없는 예전 응답(캐시 1일)이면 빈 표 */
export function kindMap(kinds: readonly LicenseKind[] | undefined): Map<string, LicenseKind> {
  return new Map((kinds ?? []).map((kind) => [kind.code, kind]));
}

/**
 * 기록들이 걸친 업종 그룹 수. 2 이상이면 타임라인 기록마다 그룹 배지를 단다(docs/40 §4.4-5) — 한 그룹뿐이면
 * 모든 줄이 같은 배지라 달지 않는다. 그룹을 모르는 기록(등록표에 없는 종류)은 세지 않는다
 */
export function groupCount(
  records: readonly Pick<PlaceRecord, "license_type">[],
  kinds: readonly LicenseKind[] | undefined,
): number {
  const byCode = kindMap(kinds);
  const groups = new Set<string>();
  for (const record of records) {
    const group = byCode.get(record.license_type)?.group;
    if (group) groups.add(group.code);
  }
  return groups.size;
}

export interface KindCount {
  label: string;
  count: number;
}

export interface GroupKinds {
  group: KindGroup;
  kinds: KindCount[];
}

export interface KindSummary {
  /** 그룹·업종 순서는 응답 `license_kinds` 순서(등록표 순서) */
  groups: GroupKinds[];
  /** 업종 이름을 모르는 기록 수(등록표에 없는 종류 — 코드를 보여 주지 않는다) */
  unknown: number;
}

/** "이 층 기록의 업종" (docs/40 §4.4-2): 그룹마다 업종 화면 이름과 기록 수 */
export function countKinds(
  records: readonly Pick<PlaceRecord, "license_type">[],
  kinds: readonly LicenseKind[] | undefined,
): KindSummary {
  const counts = new Map<string, number>();
  let unknown = 0;
  const byCode = kindMap(kinds);
  for (const record of records) {
    if (byCode.has(record.license_type)) {
      counts.set(record.license_type, (counts.get(record.license_type) ?? 0) + 1);
    } else {
      unknown += 1;
    }
  }
  const groups: GroupKinds[] = [];
  for (const kind of kinds ?? []) {
    const count = counts.get(kind.code);
    if (!count) continue;
    let entry = groups.find((g) => g.group.code === kind.group.code);
    if (!entry) {
      entry = { group: kind.group, kinds: [] };
      groups.push(entry);
    }
    entry.kinds.push({ label: kind.label, count });
  }
  return { groups, unknown };
}

/** "{업종} {n}건, …" (한 그룹의 업종들) */
export function kindCountsText(kinds: readonly KindCount[]): string {
  return kinds.map((kind) => `${kind.label} ${formatCount(kind.count)}건`).join(", ");
}

/** 업종들의 그룹 이름 — 나온 순서로 한 번씩, 여럿이면 ", " (예: "음식점·제과점") */
export function groupNames(kinds: readonly LicenseKind[]): string {
  return [...new Set(kinds.map((kind) => kind.group.name))].join(", ");
}

/**
 * 기준율 카드의 기준 업종 (docs/40 §4.4-3, 2026-12-08 사용자 결정).
 * - `unknown`: 층 응답에 `base_rate_kinds`가 없다(예전 응답) — 카드를 지금처럼, 기준 문구 없이
 * - `none`: 이 층 기록에 기준율 그룹 종류가 없다 — 카드 대신 숨김 문구
 * - `present`: 카드 + "{그룹 이름} 기록 기준"
 */
export type BaseRateBasis =
  { kind: "unknown" } | { kind: "none" } | { kind: "present"; text: string };

export function baseRateBasis(
  records: readonly Pick<PlaceRecord, "license_type">[],
  baseRateKinds: readonly LicenseKind[] | undefined,
): BaseRateBasis {
  if (!baseRateKinds || baseRateKinds.length === 0) return { kind: "unknown" };
  const codes = new Set(baseRateKinds.map((kind) => kind.code));
  if (!records.some((record) => codes.has(record.license_type))) return { kind: "none" };
  return { kind: "present", text: `${groupNames(baseRateKinds)} 기록 기준` };
}

/** 홈 데이터 규모의 업종 목록: 화면 이름을 "·"로 (docs/40 §4.1) */
export function kindLabelsText(kinds: readonly LicenseKind[]): string {
  return kinds.map((kind) => kind.label).join("·");
}

/**
 * 방법론 출처의 업종 목록 (docs/40 §4.9): 원천 이름을 "·"로, 화면 이름이 원천 이름 안에 없으면 괄호로
 * 붙인다(예: 원천 이름이 긴 종류의 짧은 화면 이름)
 */
export function kindSourceNamesText(kinds: readonly LicenseKind[]): string {
  return kinds
    .map((kind) => (kind.name.includes(kind.label) ? kind.name : `${kind.name}(${kind.label})`))
    .join("·");
}

/** 방법론 기준율 업종: 원천 이름을 "·"로 (지금 "일반음식점·휴게음식점·제과점영업") */
export function kindNamesText(kinds: readonly LicenseKind[]): string {
  return kinds.map((kind) => kind.name).join("·");
}
