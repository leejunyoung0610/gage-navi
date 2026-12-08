import Link from "next/link";

import { formatRate } from "@/lib/format";
import { homeHref, type HomeState } from "@/lib/home-state";
import {
  BAND_TEXT,
  HOME_REGION_LEVEL,
  NO_BAND_TILE,
  TEXT,
  placeTiles,
  shortName,
  tileLabel,
  type RegionItem,
} from "@/lib/regions";

/**
 * 격자 칸 지도 (docs/40 §4.1, 2026-12-03 사용자 결정). 서버 컴포넌트 — 칸마다 링크(`?gu=`)라 JS 없이 구를 고른다.
 * 칸 색은 `band`(map-1/2/3), "표본이 적어요"는 색 없이 글자로. 칸 글자와 `aria-label`에 구간 이름을 함께 쓴다
 */
export function RegionMap({
  regions,
  state,
}: {
  regions: readonly RegionItem[];
  state: HomeState;
}) {
  const tiles = placeTiles(regions);
  return (
    // 바깥 상자는 미리보기(T-125 조각)를 칸 옆에 놓는 기준 자리
    <div className="relative">
      <ul
        aria-label="서울 구 지도 — 구를 고르면 그 구의 값을 보여 드려요"
        data-region-map
        className="grid gap-1"
        style={{ gridTemplateColumns: `repeat(${HOME_REGION_LEVEL.columns}, minmax(0, 1fr))` }}
      >
        {tiles.map(({ item, column, row }) => {
          const closure = item.closure_rate;
          const ok = closure?.status === "ok" && closure.rate !== null;
          const band = ok ? closure.band : null;
          const selected = state.gu === item.code;
          return (
            <li
              key={item.code}
              style={{ gridColumnStart: column + 1, gridRowStart: row + 1 }}
              className="min-w-0"
            >
              <Link
                href={homeHref(state, { gu: item.code })}
                aria-label={tileLabel(item)}
                aria-current={selected ? "true" : undefined}
                data-band={band ?? "none"}
                data-code={item.code}
                data-col={column}
                data-row={row}
                className={`flex min-h-16 flex-col items-center justify-center rounded-lg border-2 px-0.5 py-1 text-center leading-tight hover:border-ink ${
                  band ? BAND_TEXT[band].tile : NO_BAND_TILE
                } ${selected ? "outline-brand ring-signal outline-3 outline-offset-2 ring-2 ring-inset" : ""}`}
              >
                <span aria-hidden="true" className="text-xs font-semibold break-all">
                  {shortName(item.name)}
                </span>
                <span aria-hidden="true" className="text-xs font-bold tabular-nums lg:text-sm">
                  {closure?.status === "insufficient_sample"
                    ? TEXT.insufficient
                    : ok && closure.rate !== null
                      ? formatRate(closure.rate)
                      : null}
                </span>
                {band ? (
                  <span aria-hidden="true" className="text-xs">
                    {BAND_TEXT[band].short}
                  </span>
                ) : null}
              </Link>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
