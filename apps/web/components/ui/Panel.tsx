import { useId, type ReactNode } from "react";

import { TYPE } from "./type";

/**
 * 면 (T-141, docs/40 §1.1 "면으로 묶고 간격으로 나눈다"). 쪽 바탕(`surface`) 위의 흰 면 하나가 구역 하나다.
 * 좁은 화면은 화면 폭 그대로(위아래 선만), 640px부터 둥근 면. 그림자는 쓰지 않는다 — 떠 있는 것(시트)만 그림자
 */
export const PANEL =
  "bg-raised border-line border-y px-5 py-6 sm:rounded-2xl sm:border sm:px-7 sm:py-7";

/** 면 묶음이 놓이는 읽는 화면 본문. 좁은 화면은 좌우 여백 없이 면이 화면 끝까지 */
export const PAGE_MAIN = "max-w-page mx-auto w-full space-y-3 py-3 sm:space-y-4 sm:px-4 sm:py-8";

/** 면 밖 글자·단추(좁은 화면에서 면 안 글자와 같은 선) */
export const OUTSIDE_PANEL = "px-5 sm:px-0";

export function Panel({
  title,
  description,
  level = 2,
  label,
  className = "",
  children,
}: {
  /** 제목이 있으면 그 제목으로 이름 붙은 region이 된다 */
  title?: ReactNode;
  description?: ReactNode;
  level?: 1 | 2;
  /** 제목을 따로 그리지 않을 때 region 이름 */
  label?: string;
  className?: string;
  children: ReactNode;
}) {
  const id = useId();
  const Heading = level === 1 ? "h1" : "h2";
  return (
    <section
      aria-labelledby={title ? id : undefined}
      aria-label={title ? undefined : label}
      className={`${PANEL} ${className}`.trim()}
    >
      {title && (
        <header className="mb-4">
          <Heading id={id} className={level === 1 ? TYPE.pageTitle : TYPE.sectionTitle}>
            {title}
          </Heading>
          {description && <p className={`${TYPE.lead} mt-1`}>{description}</p>}
        </header>
      )}
      {children}
    </section>
  );
}
