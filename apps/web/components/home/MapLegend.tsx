import { BANDS, BAND_TEXT, NO_BAND_TILE, TEXT } from "@/lib/regions";

/**
 * 지도 범례와 한계 한 줄 (docs/40 §4.1). 지도 가까이에 둔다. 범례 문구는 사전 등록(docs/10 §7.5) 그대로
 */
export function MapLegend() {
  return (
    <div className="text-sm">
      <ul aria-label="지도 색 범례 (3년 내 폐업률)" className="flex flex-wrap gap-x-3 gap-y-1">
        {BANDS.map((band) => (
          <li key={band} className="flex items-center gap-1.5">
            <span
              aria-hidden="true"
              className={`h-3.5 w-3.5 rounded-sm border ${BAND_TEXT[band].tile}`}
            />
            {BAND_TEXT[band].label}
          </li>
        ))}
        <li className="flex items-center gap-1.5">
          <span aria-hidden="true" className={`h-3.5 w-3.5 rounded-sm border ${NO_BAND_TILE}`} />
          {TEXT.insufficient}(색 없음)
        </li>
      </ul>
      <p className="text-muted mt-1">{TEXT.legendNote}</p>
      <p className="text-muted">{TEXT.limitNote}</p>
    </div>
  );
}
