import Link from "next/link";

import { SITE_NAME } from "@/lib/share";

// docs/40 §3: 서비스명, 메뉴(자리 이력 · 데이터와 방법). 정책자금·폐업 지원·내 사업장은
// 보류 모듈이라 넣지 않는다(ADR-030, T-107). 모듈을 다시 시작할 때 넣는다.
// 1024px 미만에서는 하단 탭(MobileTabBar)이 메뉴를 대신해 메뉴를 숨긴다(docs/40 §3, T-121)
export const MENU = [
  { href: "/", label: "자리 이력" },
  { href: "/methodology", label: "데이터와 방법" },
] as const;

// (T-141) 서비스명과 메뉴를 한 줄(높이 48px, 데스크톱 64px)에 둔다 — 두 줄이던 헤더가 첫 화면을 차지했다
export function SiteHeader() {
  return (
    <header className="border-line bg-raised border-b">
      <div className="max-w-page lg:max-w-wide mx-auto flex h-12 items-center justify-between px-5 lg:h-16">
        <Link
          href="/"
          className="text-brand min-h-touch inline-flex items-center text-xl font-bold"
        >
          {SITE_NAME}
        </Link>
        <nav aria-label="주 메뉴" className="hidden lg:block">
          <ul className="flex gap-1">
            {MENU.map((item) => (
              <li key={item.href}>
                <Link
                  href={item.href}
                  className="text-muted hover:text-brand-hover min-h-touch hover:bg-chip inline-flex items-center rounded-lg px-3 text-sm font-medium"
                >
                  {item.label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
      </div>
    </header>
  );
}
