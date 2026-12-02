import type { ButtonHTMLAttributes } from "react";

import { FOCUS_RING } from "./focus";

/**
 * 켜고 끄는 칩. 선택 상태는 색만으로 전하지 않는다(docs/40 §1-5): aria-pressed + 글자 "✓".
 * signal(라임)은 선택 표시 테두리에만 쓴다 — 글자 색으로 쓰지 않는다(ADR-032)
 */
export function Chip({
  selected,
  className = "",
  children,
  ...props
}: Omit<ButtonHTMLAttributes<HTMLButtonElement>, "aria-pressed" | "type"> & { selected: boolean }) {
  const look = selected
    ? "bg-brand text-raised border-signal font-bold"
    : "bg-chip text-ink border-line hover:border-brand-hover";
  return (
    <button
      type="button"
      aria-pressed={selected}
      className={`min-h-touch inline-flex items-center gap-1 rounded-full border-2 px-4 text-sm ${look} ${FOCUS_RING} ${className}`.trim()}
      {...props}
    >
      {selected && <span aria-hidden="true">✓</span>}
      {children}
    </button>
  );
}
