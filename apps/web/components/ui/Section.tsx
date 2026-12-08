import { useId, type ReactNode } from "react";

import { TYPE } from "./type";

/** 제목이 있는 구역(면 안의 묶음이나 면 없는 화면). 제목으로 이름 붙은 region이 된다. 면은 `Panel` */
export function Section({
  title,
  level = 2,
  className = "",
  children,
}: {
  title: string;
  level?: 2 | 3;
  className?: string;
  children: ReactNode;
}) {
  const id = useId();
  const Heading = level === 2 ? "h2" : "h3";
  return (
    <section aria-labelledby={id} className={`mt-8 ${className}`.trim()}>
      <Heading id={id} className={level === 2 ? TYPE.sectionTitle : TYPE.groupTitle}>
        {title}
      </Heading>
      <div className="mt-3">{children}</div>
    </section>
  );
}
