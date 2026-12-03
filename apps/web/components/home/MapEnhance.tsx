"use client";

import { useEffect } from "react";

import type { TilePreview } from "@/lib/regions";

/** 조각을 붙이는 입력 방식 (docs/40 §1 — 서버는 기기를 가르지 않는다, ADR-027·032) */
export const FINE_POINTER_QUERY = "(hover: hover) and (pointer: fine)";

/**
 * 데스크톱 조각 로더 (docs/40 §4.1 "T-125에서 정한 것"). 마우스처럼 올릴 수 있는 정밀 포인터에서만 조각을
 * `import()`로 불러온다 — 터치 기기(`pointer: coarse`)에서는 내려받지도 붙이지도 않는다. 아무것도 그리지 않는다
 * (같은 URL은 같은 HTML). 조각이 없어도 지도 칸 링크는 그대로 동작한다
 */
export function MapEnhance({ previews }: { previews: readonly TilePreview[] }) {
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    if (!window.matchMedia(FINE_POINTER_QUERY).matches) return;
    let detach: (() => void) | null = null;
    let cancelled = false;
    void import("@/components/home/map-enhance-fine").then(({ attachFine }) => {
      if (!cancelled) detach = attachFine(document, previews);
    });
    return () => {
      cancelled = true;
      detach?.();
    };
  }, [previews]);
  return null;
}
