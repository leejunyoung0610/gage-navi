import Link from "next/link";

import { RateText } from "@/components/home/RateText";
import { MAX_PINS, pinHref, unpinHref, type HomeState } from "@/lib/home-state";
import { TEXT, type RegionItem, type RegionsData } from "@/lib/regions";

/** 비교 문구 (docs/40 §4.1 "T-125에서 정한 것", 2026-12-03 사용자 결정) */
export const PIN_TEXT = {
  add: "비교에 담기",
  remove: "비교에서 빼기",
  full: `비교는 ${MAX_PINS}곳까지 담을 수 있어요. 하나를 빼면 담을 수 있어요.`,
  heading: "담은 구 나란히 보기",
  note: "담은 순서대로 보여요. 신뢰구간이 겹치면 차이가 없을 수도 있어요.",
} as const;

const LINK = "min-h-touch inline-flex items-center text-sm font-semibold text-brand underline";

/**
 * 고른 구를 비교에 담기·빼기 (T-125). 링크(`?pin=`)라 JS 없이 동작한다. 3곳이 차면 담기 링크 대신
 * 이유를 글자로 보여 준다(브라우저 `alert` 아님). 서울 전체(구를 고르지 않음)는 담지 않는다
 */
export function PinControl({ state, name }: { state: HomeState; name: string }) {
  const gu = state.gu;
  if (gu === null) return null;
  if (state.pins.includes(gu)) {
    return (
      <Link href={unpinHref(state, gu)} className={LINK} aria-label={`${name} ${PIN_TEXT.remove}`}>
        {PIN_TEXT.remove}
      </Link>
    );
  }
  const href = pinHref(state, gu);
  if (href === null) {
    return (
      <p role="status" className="text-sm font-semibold">
        {PIN_TEXT.full}
      </p>
    );
  }
  return (
    <Link href={href} className={LINK} aria-label={`${name} ${PIN_TEXT.add}`}>
      {PIN_TEXT.add}
    </Link>
  );
}

/**
 * 담은 구 나란히 보기 (T-125). **담은 순서 그대로**, 정렬·순위 없음(ADR-005). 구마다 값·신뢰구간·구간
 * 이름(서울 기준 — 사전 등록한 비교, docs/10 §7.5)만 쓰고, 구끼리 높다·낮다를 판정하는 문구는 쓰지 않는다
 */
export function PinList({
  state,
  data,
  headingId,
}: {
  state: HomeState;
  data: RegionsData;
  headingId: string;
}) {
  const items = state.pins
    .map((code) => data.regions.find((item) => item.code === code))
    .filter((item): item is RegionItem => item !== undefined);
  if (items.length === 0) return null;
  return (
    <section aria-labelledby={headingId} className="border-line rounded-xl border p-3">
      <h2 id={headingId} className="font-bold">
        {PIN_TEXT.heading}
      </h2>
      <p className="text-muted text-sm">{PIN_TEXT.note}</p>
      <p className="mt-2 text-sm">
        {TEXT.seoul} <RateText closure={data.seoul.closure_rate} seoul={null} />
      </p>
      <ol className="mt-2 grid gap-2 lg:grid-cols-3">
        {items.map((item) => (
          <li key={item.code} className="bg-raised border-line rounded-lg border p-2">
            {/* 이름 줄에 빼기 링크를 함께 둬 좁은 시트에서 높이를 줄인다(결정 8) */}
            <div className="flex items-center justify-between gap-2">
              <p className="font-semibold">{item.name}</p>
              <Link
                href={unpinHref(state, item.code)}
                className={`${LINK} -my-2.5`}
                aria-label={`${item.name} ${PIN_TEXT.remove}`}
              >
                빼기
              </Link>
            </div>
            <p>
              <RateText closure={item.closure_rate} seoul={data.seoul.closure_rate} compact />
            </p>
          </li>
        ))}
      </ol>
    </section>
  );
}
