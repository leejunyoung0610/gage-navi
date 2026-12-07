/**
 * 업종 등록표 읽기 — 테스트 전용 (T-132, ADR-033).
 *
 * 정본은 API 저장소 등록표 `services/api/app/location/license_kinds.toml`이다. 웹 소스는 업종 코드·이름을
 * 갖지 않고 응답 `license_kinds`·`base_rate_kinds`(docs/30 §2)만 그린다. 테스트는 이 파일에서 응답과
 * 같은 값을 만들어, 등록표 값 + 컴포넌트 = 지금 화면 문구인지 본다.
 *
 * 등록표가 쓰는 TOML 모양(`[[group]]`·`[[kind]]` 표와 `키 = "글자"` 줄)만 읽는다. 등록표 검증은
 * API(`app/location/kinds.py`, `tests/unit/test_license_kinds.py`)가 한다.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import type { components } from "@/lib/api/types";

export type LicenseKind = components["schemas"]["LicenseKindOut"];

export const REGISTRY_PATH = join(
  import.meta.dirname,
  "../../../../services/api/app/location/license_kinds.toml",
);

type Table = { section: "group" | "kind"; values: Record<string, string> };

function tables(text: string): Table[] {
  const out: Table[] = [];
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    const header = /^\[\[(group|kind)\]\]$/.exec(line);
    if (header) {
      out.push({ section: header[1] as Table["section"], values: {} });
      continue;
    }
    // 줄 끝 주석은 무시한다. 배열 값(no_fixed_place_categories)·불 값(active)은 화면에 쓰지 않는다
    const pair = /^([a-z_]+)\s*=\s*"([^"]*)"/.exec(line);
    const current = out.at(-1);
    if (pair && current) current.values[pair[1]!] = pair[2]!;
  }
  return out;
}

/** 등록표 순서의 모든 종류 — 응답 `license_kinds` 항목과 같은 모양(label이 없으면 name) */
export function registryKinds(): LicenseKind[] {
  const all = tables(readFileSync(REGISTRY_PATH, "utf8"));
  const groups = new Map(
    all
      .filter((table) => table.section === "group")
      .map(({ values }) => [
        values.code!,
        {
          code: values.code!,
          name: values.name!,
          shape: values.shape! as LicenseKind["group"]["shape"],
        },
      ]),
  );
  return all
    .filter((table) => table.section === "kind")
    .map(({ values }) => ({
      code: values.code!,
      name: values.name!,
      label: values.label ?? values.name!,
      group: groups.get(values.group!)!,
    }));
}

/**
 * 응답 `license_kinds`와 같은 방법(docs/30 §2): 기록의 종류 코드 중 등록표에 있는 것만, 등록표 순서로
 * 한 번씩
 */
export function kindsFor(codes: Iterable<string>): LicenseKind[] {
  const wanted = new Set(codes);
  return registryKinds().filter((kind) => wanted.has(kind.code));
}
