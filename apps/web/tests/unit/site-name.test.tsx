/**
 * 서비스 이름 (T-117 수용 기준): README 제목에 "(가칭)"이 없고, 화면·manifest·메타데이터의 이름이 같다
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { metadata } from "@/app/layout";
import manifest from "@/app/manifest";
import { SiteHeader } from "@/components/SiteHeader";
import { SITE_NAME } from "@/lib/share";

const repo = join(import.meta.dirname, "../../../..");

describe("서비스 이름", () => {
  it("README 제목에 (가칭)이 없고 이름이 같다", () => {
    const title = readFileSync(join(repo, "README.md"), "utf8").split("\n")[0];
    expect(title).toBe(`# ${SITE_NAME}`);
  });

  it("manifest name·short_name", () => {
    expect(manifest()).toMatchObject({ name: SITE_NAME, short_name: SITE_NAME });
  });

  it("메타데이터 title·applicationName·appleWebApp", () => {
    expect(metadata.title).toEqual({ default: SITE_NAME, template: `%s | ${SITE_NAME}` });
    expect(metadata.applicationName).toBe(SITE_NAME);
    expect(metadata.appleWebApp).toMatchObject({ title: SITE_NAME });
  });

  it("화면 머리글", () => {
    expect(renderToStaticMarkup(<SiteHeader />)).toContain(`>${SITE_NAME}</a>`);
  });
});
