import type { MetadataRoute } from "next";

import { SITE_NAME, SITE_TAGLINE } from "@/lib/share";
import { COLORS } from "@/lib/tokens";

// docs/40 §8
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: SITE_NAME,
    short_name: SITE_NAME,
    // 지금 서비스가 하는 일만 적는다 — 보류 모듈(ADR-030)을 말하지 않는다(tests/unit/site-name.test.tsx)
    description: `${SITE_TAGLINE}. 서울 식품 업소 인허가 공공데이터로 그 층의 가게 이력과, 비슷한 자리에서 새로 연 가게가 3년 안에 문을 닫은 비율을 보여 드려요.`,
    lang: "ko",
    start_url: "/",
    scope: "/",
    display: "standalone",
    background_color: COLORS.raised,
    theme_color: COLORS.brand,
    icons: [
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      {
        src: "/icons/icon-maskable-192.png",
        sizes: "192x192",
        type: "image/png",
        purpose: "maskable",
      },
      {
        src: "/icons/icon-maskable-512.png",
        sizes: "512x512",
        type: "image/png",
        purpose: "maskable",
      },
    ],
  };
}
