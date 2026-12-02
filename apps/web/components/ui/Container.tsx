import type { ReactNode } from "react";

/** 폭 토큰(ADR-032): 읽는 화면은 page 45rem, 홈 작업대는 wide 72.5rem */
export type ContainerWidth = "page" | "wide";

const WIDTH: Record<ContainerWidth, string> = { page: "max-w-page", wide: "max-w-wide" };

export function Container({
  width = "page",
  className = "",
  children,
}: {
  width?: ContainerWidth;
  className?: string;
  children: ReactNode;
}) {
  return (
    <div data-width={width} className={`mx-auto w-full px-4 ${WIDTH[width]} ${className}`.trim()}>
      {children}
    </div>
  );
}
