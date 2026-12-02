import type { ButtonHTMLAttributes } from "react";

import { FOCUS_RING } from "./focus";

export type ButtonVariant = "primary" | "secondary";

const VARIANT: Record<ButtonVariant, string> = {
  // 상태 색(올렸을 때·누를 때)은 brand-hover 하나만 쓴다(ADR-032)
  primary: "bg-brand text-raised hover:bg-brand-hover active:bg-brand-hover",
  secondary:
    "border-line bg-raised text-brand border hover:border-brand-hover active:border-brand-hover",
};

/** 터치 영역 44px(min-h-touch), 기본 type="button"(폼 안에서 뜻하지 않게 제출하지 않게) */
export function Button({
  variant = "primary",
  type = "button",
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: ButtonVariant }) {
  return (
    <button
      type={type}
      data-variant={variant}
      className={`min-h-touch rounded-lg px-4 font-bold disabled:opacity-60 ${VARIANT[variant]} ${FOCUS_RING} ${className}`.trim()}
      {...props}
    />
  );
}
