import Link from "next/link";

import { SITE_NAME } from "@/lib/share";

// docs/40 §3: 서비스명, 메뉴(자리 이력 · 데이터와 방법). 정책자금·폐업 지원·내 사업장은
// 보류 모듈이라 넣지 않는다(ADR-030, T-107). 모듈을 다시 시작할 때 넣는다.
// 1024px 미만에서는 하단 탭(MobileTabBar)이 메뉴를 대신해 메뉴를 숨긴다(docs/40 §3, T-121)
export const MENU = [
  { href: "/", label: "자리 이력" },
  { href: "/methodology", label: "데이터와 방법" },
] as const;

export function SiteHeader() {
  return (
    <header className="border-line border-b">
      <div className="max-w-page lg:max-w-wide mx-auto px-4">
        <Link
          href="/"
          className="text-brand min-h-touch inline-flex items-center text-xl font-bold"
        >
          {SITE_NAME}
        </Link>
        <nav aria-label="주 메뉴" className="hidden lg:block">
          <ul className="-mx-2 flex flex-wrap">
            {MENU.map((item) => (
              <li key={item.href}>
                <Link
                  href={item.href}
                  className="text-ink hover:text-brand-hover min-h-touch inline-flex items-center px-2"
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
