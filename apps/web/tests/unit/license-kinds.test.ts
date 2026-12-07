/**
 * 웹에 업종 상수를 두지 않는다 (T-132 수용 기준, ADR-033).
 *
 * 업종 이름·그룹은 서버 값(docs/30 §2 `license_kinds`, `base_rate_kinds`)으로만 그린다. 웹 소스
 * (`app/`·`components/`·`lib/`)에 등록표의 종류 코드가 글자로 나오면 실패한다 — 코드로 이름을 정하는
 * 상수표나 `license_type.general_restaurant` 같은 접근이 생기지 않게. 종류 목록은 등록표에서 읽으므로
 * 등록표에 종류를 더하면(T-111) 검사도 따라 넓어진다.
 *
 * 검사하지 않는 것:
 * - `lib/api/types.ts`: OpenAPI 생성물(손으로 고치지 않는다). 사전 등록한 `LicenseTypeOut`의 필드
 *   이름이 종류 코드다
 * - `tests/`: 테스트 고정값은 응답 모양을 흉내 내려고 코드를 쓴다
 * - 업종 이름 글자("일반음식점" 등): T-111(docs/40 §13.6)에서 범위 문장(홈 데이터 규모, 방법론 출처·한계)을
 *   응답 값(`coverage.license_kinds`·`base_rate_kinds`)으로 바꿨다. 남은 고정 문구는 기준율 카드 숨김 문구
 *   ("음식점 기록이 없어" — 2026-12-08 사용자 결정 문구)와 방법론 W0 정의 문장(과거 측정의 정의)이다
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";

import { describe, expect, it } from "vitest";

import { registryKinds } from "./license-kinds";

const root = join(import.meta.dirname, "../..");
const SOURCE_DIRS = ["app", "components", "lib"];
const GENERATED = "lib/api/types.ts";
const TEXT_FILE = /\.(ts|tsx|js|jsx|mjs|cjs|css|json|md)$/;

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return files(path);
    return TEXT_FILE.test(name) ? [path] : [];
  });
}

const codes = registryKinds().map((kind) => kind.code);
// 코드는 영문 소문자·숫자·밑줄뿐이다(등록표 검증). 낱말 경계로 찾아 `bakery`가 다른 낱말 안에 든 경우는 빼고
// `"bakery"`·`bakery:`·`.bakery`는 모두 잡는다
const codePattern = new RegExp(`\\b(${codes.join("|")})\\b`, "g");

function codesIn(text: string): string[] {
  return [...new Set(text.match(codePattern) ?? [])];
}

const sources = SOURCE_DIRS.flatMap((dir) => files(join(root, dir)))
  .map((path) => relative(root, path).split("\\").join("/"))
  .filter((path) => path !== GENERATED);

describe("웹 소스에 업종(인허가 종류) 코드가 없다", () => {
  it("등록표에서 종류 코드를 읽었다", () => {
    expect(codes.length).toBeGreaterThanOrEqual(3);
    expect(codes).toEqual(
      expect.arrayContaining(["general_restaurant", "rest_restaurant", "bakery"]),
    );
  });

  it("검사 방법이 코드를 찾아낸다(생성 파일로 확인)", () => {
    // 생성 파일에는 사전 등록한 종류별 결과의 필드 이름으로 코드가 있다 — 검사가 헛돌지 않는지 본다
    const generated = readFileSync(join(root, GENERATED), "utf8");
    expect(codesIn(generated)).toEqual(expect.arrayContaining(["bakery"]));
    expect(codesIn('const x = { bakery: "가상" }; y.license_type.bakery;')).toEqual(["bakery"]);
    expect(codesIn("const bakeryCount = 1; // 가상 예시")).toEqual([]);
  });

  it("app·components·lib 어디에도 없다 (lib/api/types.ts 제외)", () => {
    expect(sources.length).toBeGreaterThan(20);
    const found = sources
      .map((path) => ({ path, codes: codesIn(readFileSync(join(root, path), "utf8")) }))
      .filter((hit) => hit.codes.length > 0);
    expect(found).toEqual([]);
  });
});
