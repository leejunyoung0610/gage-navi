/**
 * 이 층 기록의 업종 (docs/40 §4.4-2, §13.3 "업종은 목록·범례의 글자로", T-111). 서버 컴포넌트.
 *
 * 연대기 그림 바로 아래(그림이 없어도) 그룹마다 "{모양} {그룹 이름} {업종} {n}건, …". 막대는 업종으로
 * 나누지 않는다. 값은 응답 `history`를 `license_kinds`로 센다 — 웹에 업종을 두지 않는다(ADR-033)
 */
import { GroupBadge } from "@/components/GroupMark";
import { formatCount } from "@/lib/format";
import { countKinds, kindCountsText } from "@/lib/kinds";
import type { LicenseKind, PlaceRecord } from "@/lib/place";

export const FLOOR_KINDS_TITLE = "이 층 기록의 업종";

export function FloorKinds({
  history,
  licenseKinds,
}: {
  history: readonly Pick<PlaceRecord, "license_type">[];
  /** 응답 `license_kinds`. 이 필드가 없는 예전 응답(캐시 1일)이면 업종을 모르는 기록으로 센다 */
  licenseKinds: readonly LicenseKind[] | undefined;
}) {
  const { groups, unknown } = countKinds(history, licenseKinds);
  if (groups.length === 0 && unknown === 0) return null;
  return (
    <div className="border-line mt-5 border-t pt-4 text-sm first:mt-0 first:border-t-0 first:pt-0">
      <p id="floor-kinds-title" className="text-muted">
        {FLOOR_KINDS_TITLE}
      </p>
      <ul aria-labelledby="floor-kinds-title" className="mt-1 space-y-1">
        {groups.map(({ group, kinds }) => (
          <li key={group.code} className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
            <GroupBadge group={group} /> <span>{kindCountsText(kinds)}</span>
          </li>
        ))}
        {unknown > 0 && <li>업종 이름을 알 수 없는 기록 {formatCount(unknown)}건</li>}
      </ul>
    </div>
  );
}
