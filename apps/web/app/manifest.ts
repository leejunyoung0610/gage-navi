import type { MetadataRoute } from "next";

import { COLORS } from "@/lib/tokens";

// docs/40 §8
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "가게내비",
    short_name: "가게내비",
    description: "자리 계약·정책자금·폐업 결정을 공공데이터와 공고 기준으로 도와요.",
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
