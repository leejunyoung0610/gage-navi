/**
 * 업종 그룹 모양·배지 (docs/40 §13.3, T-111). 그룹을 색이 아니라 글자와 모양으로 가른다(§1-5).
 *
 * 어느 그룹이 어느 모양인지는 응답 `group.shape`(등록표 `[[group]]`의 `shape` — docs/30 §2)로만 안다.
 * 웹은 모양 이름 → 그림만 갖는다(ADR-033 "웹에 업종 상수를 두지 않는다"). 모양 이름 목록은 API
 * `kinds.GROUP_SHAPES`와 같다(생성 타입이 목록을 묶는다). 그림은 글자 색 하나(`currentColor`)라 새 색이 없다.
 */
import type { ReactNode } from "react";

import type { GroupShape, KindGroup } from "@/lib/kinds";

const SHAPES: Record<GroupShape, ReactNode> = {
  circle: <circle cx="6" cy="6" r="5" />,
  triangle: <path d="M6 0.8 11.6 11H0.4z" />,
  square: <rect x="1.2" y="1.2" width="9.6" height="9.6" />,
  diamond: <path d="M6 0 12 6 6 12 0 6z" />,
  star: (
    <path d="M6 0.4 7.6 4.2 11.7 4.5 8.6 7.2 9.5 11.3 6 9.1 2.5 11.3 3.4 7.2 0.3 4.5 4.4 4.2z" />
  ),
};

/** 그룹 모양 하나. 화면 읽기 프로그램에는 숨긴다(옆의 그룹 이름이 같은 뜻). 모르는 모양 이름이면 그리지 않는다 */
export function GroupMark({ shape }: { shape: GroupShape | undefined }) {
  const body = shape === undefined ? undefined : SHAPES[shape];
  if (body === undefined) return null;
  return (
    <svg
      aria-hidden="true"
      data-shape={shape}
      viewBox="0 0 12 12"
      className="h-3 w-3 shrink-0 fill-current"
    >
      {body}
    </svg>
  );
}

/** 그룹 배지 "{모양} {그룹 이름}" — `chip` 바탕(상태 배지의 테두리 둥근 모양과 다르다) */
export function GroupBadge({ group }: { group: KindGroup }) {
  return (
    <span
      data-testid="group-badge"
      className="bg-chip text-ink inline-flex items-center gap-1 rounded px-1.5 text-xs"
    >
      <GroupMark shape={group.shape} />
      {group.name}
    </span>
  );
}
