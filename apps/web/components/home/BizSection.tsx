import Link from "next/link";

import { FOCUS_RING } from "@/components/ui/focus";
import { SCALE_LABELS } from "@/components/BaseRateCard";
import {
  BIZ_TEXT,
  closureRateView,
  survivalView,
  type BizCategoriesData,
  type BizCategoryItem,
} from "@/lib/biz";
import { formatCount, formatSnapshotLabel } from "@/lib/format";
import { homeHref, type HomeState } from "@/lib/home-state";
import { isScaleKey } from "@/lib/regions";

/** 업종 칩 하나: 링크(`?biz=`) — JS 없이 고른다. 고른 칩은 `aria-current`와 글자 "✓"(색만으로 전하지 않는다) */
function BizChip({ item, state }: { item: BizCategoryItem; state: HomeState }) {
  const selected = state.biz === item.name;
  const look = selected
    ? "bg-brand text-raised border-signal font-bold"
    : "bg-chip text-ink border-line hover:border-brand-hover";
  return (
    <li>
      <Link
        href={homeHref(state, { biz: selected ? null : item.name })}
        aria-current={selected ? "true" : undefined}
        className={`min-h-touch inline-flex items-center gap-1 rounded-full border-2 px-4 text-sm ${look} ${FOCUS_RING}`}
      >
        {selected ? <span aria-hidden="true">✓</span> : null}
        {item.name}
      </Link>
    </li>
  );
}

function excludedText(scales: readonly string[]): string | null {
  if (scales.length === 0) return null;
  return scales.map((scale) => (isScaleKey(scale) ? SCALE_LABELS[scale] : scale)).join(", ");
}

/** 고른 업종의 값 (docs/40 §4.1 업종 칩). 업종끼리 높다·낮다 판정 문구를 쓰지 않는다 */
function BizDetail({
  item,
  data,
  areaName,
  areaCode,
  headingId,
}: {
  item: BizCategoryItem;
  data: BizCategoriesData;
  areaName: string;
  areaCode: string | null;
  headingId: string;
}) {
  const rate = closureRateView(item.closure_rate);
  const survival = survivalView(item.survival);
  const open = item.open_now;
  const openCount = open
    ? areaCode === null
      ? open.seoul
      : (open.by_region[areaCode] ?? 0)
    : null;
  const basis = data.rate_basis;
  const excluded = basis ? excludedText(basis.excluded_floor_scales) : null;
  return (
    <section aria-labelledby={headingId} className="space-y-3">
      <h3 id={headingId} className="font-bold">
        {item.name}
      </h3>
      {item.is_other ? <p className="text-muted text-sm">{BIZ_TEXT.other}</p> : null}
      {item.rare_recent ? <p className="text-muted text-sm">{BIZ_TEXT.rareRecent}</p> : null}
      <dl className="space-y-3">
        <div>
          <dt className="text-muted text-sm">서울 3년 내 폐업률</dt>
          <dd>
            {rate.kind === "value" ? (
              <>
                <span className="font-bold tabular-nums">{rate.rate}</span>{" "}
                <span className="text-muted text-sm whitespace-nowrap">{rate.ci}</span>
                {rate.years ? <span className="block text-sm">{rate.years}</span> : null}
              </>
            ) : (
              <span className="font-semibold">{rate.text}</span>
            )}
          </dd>
        </div>
        <div>
          <dt className="text-muted text-sm">서울에서 절반이 닫기까지</dt>
          <dd>
            {survival.kind === "value" ? (
              <>
                <span className="font-bold tabular-nums">{survival.median}</span>{" "}
                <span className="text-muted text-sm">{survival.ci}</span>
              </>
            ) : (
              <span className="font-semibold">{survival.text}</span>
            )}
            {survival.years ? <span className="block text-sm">{survival.years}</span> : null}
          </dd>
        </div>
        <div>
          <dt className="text-muted text-sm">{areaName} 지금 영업 중</dt>
          <dd>
            {openCount === null ? (
              <span className="font-semibold">{BIZ_TEXT.notYet}</span>
            ) : (
              <>
                <span className="font-bold tabular-nums">{formatCount(openCount)}곳</span>{" "}
                <span className="text-muted text-sm">{BIZ_TEXT.openNowNote}</span>
              </>
            )}
          </dd>
        </div>
      </dl>
      {basis ? (
        <p className="text-muted text-sm">
          3년 내 폐업률은 문을 연 뒤 3년 안에 폐업 신고한 비율, 절반이 닫기까지는 문을 연 가게의
          절반이 폐업 신고하기까지 걸린 기간이에요(영업 중인 가게는 기준일까지 본 기간으로 셈).
          {excluded ? ` ${excluded} 기록은 뺐어요.` : ""}{" "}
          {formatSnapshotLabel(basis.snapshot_label)} 데이터
        </p>
      ) : null}
    </section>
  );
}

/**
 * 업종 구역 (docs/40 §4.1, T-119): 칩 = 응답 순서 그대로 — 상위 5개(`featured`) + "더 보기"
 * (`<details>`, 이름순). 폐업률 순 정렬·순위 없음. 숫자는 모두 응답에서
 */
export function BizSection({
  data,
  state,
  areaName,
  headingId,
}: {
  data: BizCategoriesData | null;
  state: HomeState;
  areaName: string;
  headingId: string;
}) {
  if (data === null || data.categories.length === 0) {
    return (
      <section aria-labelledby={headingId} className="space-y-2">
        <h2 id={headingId} className="font-bold">
          업종
        </h2>
        <p>{data === null ? "업종 지표를 불러오지 못했어요" : BIZ_TEXT.notYet}</p>
      </section>
    );
  }
  const featured = data.categories.filter((item) => item.featured);
  const more = data.categories.filter((item) => !item.featured);
  const selected = data.categories.find((item) => item.name === state.biz) ?? null;
  const moreOpen = selected !== null && !selected.featured;
  return (
    <section aria-labelledby={headingId} className="space-y-3">
      <h2 id={headingId} className="font-bold">
        업종
      </h2>
      <p className="text-muted text-sm">
        지금 영업 중인 곳이 많은 업종부터 5개를 보여 줘요. 나머지는 더 보기에서 이름순으로 있어요.
      </p>
      <ul aria-label="업종 고르기" className="flex flex-wrap gap-2">
        {featured.map((item) => (
          <BizChip key={item.name} item={item} state={state} />
        ))}
      </ul>
      {more.length > 0 ? (
        <details open={moreOpen}>
          <summary className="min-h-touch text-brand flex cursor-pointer items-center text-sm font-semibold">
            업종 {formatCount(more.length)}개 더 보기
          </summary>
          <ul aria-label="업종 더 보기" className="flex flex-wrap gap-2 pt-1">
            {more.map((item) => (
              <BizChip key={item.name} item={item} state={state} />
            ))}
          </ul>
        </details>
      ) : null}
      {selected ? (
        <BizDetail
          item={selected}
          data={data}
          areaName={areaName}
          areaCode={state.gu}
          headingId={`${headingId}-detail`}
        />
      ) : (
        <p className="text-sm">업종을 고르면 값을 보여 줘요.</p>
      )}
      <p className="text-sm">{BIZ_TEXT.reference}</p>
    </section>
  );
}
