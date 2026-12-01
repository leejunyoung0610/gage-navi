import Link from "next/link";

// docs/40 §3: 서비스명, 메뉴(자리 이력 · 데이터와 방법). 정책자금·폐업 지원·내 사업장은
// 보류 모듈이라 넣지 않는다(ADR-030, T-107). 모듈을 다시 시작할 때 넣는다
export const MENU = [
  { href: "/", label: "자리 이력" },
  { href: "/methodology", label: "데이터와 방법" },
] as const;

export function SiteHeader() {
  return (
    <header className="border-line border-b">
      <div className="max-w-page mx-auto px-4">
        <Link
          href="/"
          className="text-brand-strong min-h-touch inline-flex items-center text-xl font-bold"
        >
          가게내비
        </Link>
        <nav aria-label="주 메뉴">
          <ul className="-mx-2 flex flex-wrap">
            {MENU.map((item) => (
              <li key={item.href}>
                <Link
                  href={item.href}
                  className="text-ink hover:text-brand-strong min-h-touch inline-flex items-center px-2"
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
