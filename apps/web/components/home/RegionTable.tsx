import Link from "next/link";

import { RateText } from "@/components/home/RateText";
import { formatCount, formatDate } from "@/lib/format";
import { homeHref, type HomeState } from "@/lib/home-state";
import { TEXT, type RegionItem, type RegionsData } from "@/lib/regions";

function count(value: number | undefined, unit: string): string {
  return value === undefined ? TEXT.notYet : `${formatCount(value)}${unit}`;
}

/**
 * 표로 보기 (docs/40 §4.1). 지도와 같은 값을 응답 순서(`code` 오름차순) 그대로. 첫 줄은 서울 전체.
 * 폐업률 순 정렬 기능·순위 없음(ADR-005)
 */
export function RegionTable({ data, state }: { data: RegionsData; state: HomeState }) {
  const rows: { item: RegionItem; isSeoul: boolean }[] = [
    { item: data.seoul, isSeoul: true },
    ...data.regions.map((item) => ({ item, isSeoul: false })),
  ];
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <caption className="text-muted caption-bottom pt-2 text-left text-xs">
          서울 구별 3년 내 폐업률·지금 영업 중·기록 수.
          {data.closure_rate_basis
            ? ` 3년 내 폐업률 · ${formatDate(data.closure_rate_basis.as_of)} 데이터.`
            : ""}
          {data.count_basis
            ? ` 지금 영업 중·기록 수 · ${formatDate(data.count_basis.data_as_of)} 데이터.`
            : ""}
        </caption>
        <thead>
          <tr className="border-line border-b">
            <th scope="col" className="py-2 pr-2">
              구
            </th>
            <th scope="col" className="py-2 pr-2">
              3년 내 폐업률
            </th>
            <th scope="col" className="py-2 pr-2">
              지금 영업 중
            </th>
            <th scope="col" className="py-2">
              기록 수
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ item, isSeoul }) => {
            const selected = isSeoul ? state.gu === null : state.gu === item.code;
            return (
              <tr
                key={item.code}
                className={`border-line border-b align-top ${selected ? "bg-chip" : ""}`}
              >
                <th scope="row" className="py-2 pr-2 font-semibold">
                  <Link
                    href={homeHref(state, { gu: isSeoul ? null : item.code })}
                    aria-current={selected ? "true" : undefined}
                    className="underline"
                  >
                    {isSeoul ? TEXT.seoul : item.name}
                  </Link>
                </th>
                <td className="py-2 pr-2">
                  <RateText
                    closure={item.closure_rate}
                    seoul={isSeoul ? null : data.seoul.closure_rate}
                  />
                </td>
                <td className="py-2 pr-2 tabular-nums">{count(item.counts?.open_now, "곳")}</td>
                <td className="py-2 tabular-nums">{count(item.counts?.records, "건")}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
