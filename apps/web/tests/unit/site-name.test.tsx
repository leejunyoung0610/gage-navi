/**
 * 서비스 이름 (T-117 수용 기준): README 제목에 "(가칭)"이 없고, 화면·manifest·메타데이터의 이름이 같다.
 * 홈 기본 제목은 "이름: 설명 문구"(docs/00 §8), manifest 설명은 금지 표현(docs/40 §6)과 보류 모듈(ADR-030)을 말하지 않는다
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { metadata } from "@/app/layout";
import manifest from "@/app/manifest";
import { SiteHeader } from "@/components/SiteHeader";
import { HOME_DESCRIPTION, HOME_TITLE, SITE_NAME, SITE_TAGLINE, shareMetadata } from "@/lib/share";

const repo = join(import.meta.dirname, "../../../..");

/** docs/40 §6의 목록 줄(`- **{label}**: a, b, …`)을 그대로 읽는다(목록을 테스트에 따로 베끼지 않는다) */
function listFromDocs(label: string): string[] {
  const doc = readFileSync(join(repo, "docs/40-frontend.md"), "utf8");
  const line =
    new RegExp(`^\\s*- \\*\\*${label}\\*\\*(?:\\([^)]*\\))?: (.+)$`, "m").exec(doc)?.[1] ?? "";
  return line
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}

describe("서비스 이름", () => {
  it("README 제목에 (가칭)이 없고 이름이 같다", () => {
    const title = readFileSync(join(repo, "README.md"), "utf8").split("\n")[0];
    expect(title).toBe(`# ${SITE_NAME}`);
  });

  it("manifest name·short_name", () => {
    expect(manifest()).toMatchObject({ name: SITE_NAME, short_name: SITE_NAME });
  });

  it("홈 기본 제목은 '이름: 설명 문구', 하위 페이지 틀은 '%s | 이름'", () => {
    expect(SITE_TAGLINE).toBe("도장 찍기 전에 보는 자리 이력");
    expect(HOME_TITLE).toBe(`${SITE_NAME}: ${SITE_TAGLINE}`);
    const home = shareMetadata({ title: null, description: HOME_DESCRIPTION, image: "home" });
    expect(home.openGraph?.title).toBe(HOME_TITLE);
    expect(home.twitter?.title).toBe(HOME_TITLE);
  });

  it("메타데이터 title·applicationName·appleWebApp", () => {
    expect(metadata.title).toEqual({ default: HOME_TITLE, template: `%s | ${SITE_NAME}` });
    expect(metadata.applicationName).toBe(SITE_NAME);
    expect(metadata.appleWebApp).toMatchObject({ title: SITE_NAME });
  });

  it("화면 머리글", () => {
    expect(renderToStaticMarkup(<SiteHeader />)).toContain(`>${SITE_NAME}</a>`);
  });

  it("manifest 설명은 설명 문구로 시작하고 지금 서비스가 하는 일만 말한다", () => {
    const description = manifest().description ?? "";
    expect(description.startsWith(`${SITE_TAGLINE}.`)).toBe(true);
    expect(description).toContain("인허가 공공데이터");
    expect(description).toContain("3년 안에 문을 닫은 비율");
  });

  it("manifest 설명·설명 문구에 금지 표현과 보류 모듈 말이 없다 (docs/40 §6, ADR-030)", () => {
    const banned = listFromDocs("금지 표현");
    // 보류 모듈 말은 서비스 이름·설명 문구·manifest·홈 제목에만 적용한다(화면 본문의 통계 용어는 대상 아님)
    const held = listFromDocs("보류 모듈 말");
    expect(banned).toContain("망한 자리"); // docs/40 §6 줄을 제대로 읽었는지
    expect(held).toEqual(expect.arrayContaining(["정책자금", "폐업", "공고"]));
    const m = manifest();
    for (const text of [
      SITE_NAME,
      m.name ?? "",
      m.short_name ?? "",
      m.description ?? "",
      SITE_TAGLINE,
      HOME_TITLE,
    ]) {
      for (const word of [...banned, ...held]) expect(text, word).not.toContain(word);
    }
  });
});
