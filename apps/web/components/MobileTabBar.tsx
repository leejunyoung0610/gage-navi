"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

/**
 * 모바일 하단 탭 (docs/40 §3, 2026-12-02 사용자 결정 · 가는 곳은 2026-12-03 T-121).
 * 1024px 미만에서만 보이고 데스크톱은 헤더 메뉴를 쓴다. 링크라 JS 없이 동작한다
 * (현재 위치는 서버 렌더 때도 경로로 정해진다). 관리자 화면에는 두지 않는다
 */
export const TABS = [
  { key: "map", href: "/", label: "지도" },
  { key: "search", href: "/#address-search", label: "주소 찾기" },
  { key: "methodology", href: "/methodology", label: "데이터와 방법" },
] as const;

type TabKey = (typeof TABS)[number]["key"];

/** 경로 → 현재 탭. `/place/**`는 주소 검색의 결과 화면이라 "주소 찾기" */
export function currentTab(pathname: string): TabKey | null {
  if (pathname === "/") return "map";
  if (pathname === "/place" || pathname.startsWith("/place/")) return "search";
  if (pathname === "/methodology" || pathname.startsWith("/methodology/")) return "methodology";
  return null;
}

function TabIcon({ kind }: { kind: TabKey }) {
  return (
    <svg width="22" height="22" viewBox="0 0 22 22" aria-hidden="true" fill="currentColor">
      {kind === "map" && (
        <g>
          <rect x="2" y="3" width="8" height="7" rx="1.5" />
          <rect x="12" y="3" width="8" height="7" rx="1.5" opacity=".6" />
          <rect x="2" y="12" width="8" height="7" rx="1.5" opacity=".6" />
          <rect x="12" y="12" width="8" height="7" rx="1.5" />
        </g>
      )}
      {kind === "search" && (
        <g fill="none" stroke="currentColor" strokeWidth="2">
          <circle cx="9.5" cy="9.5" r="6" />
          <path d="M14 14l5.5 5.5" strokeLinecap="round" />
        </g>
      )}
      {kind === "methodology" && (
        <g>
          <rect x="3" y="12" width="4" height="7" opacity=".5" />
          <rect x="9" y="8" width="4" height="11" opacity=".75" />
          <rect x="15" y="4" width="4" height="15" />
        </g>
      )}
    </svg>
  );
}

export function MobileTabBar() {
  const pathname = usePathname();
  if (pathname.startsWith("/admin")) return null;
  const current = currentTab(pathname);
  return (
    <nav
      aria-label="하단 탭"
      className="border-line bg-raised fixed inset-x-0 bottom-0 z-30 border-t pb-[env(safe-area-inset-bottom)] lg:hidden"
    >
      <ul className="grid grid-cols-3">
        {TABS.map((tab) => {
          const active = current === tab.key;
          return (
            <li key={tab.key}>
              <Link
                href={tab.href}
                aria-current={active ? "page" : undefined}
                className={`flex h-16 flex-col items-center justify-center border-t-3 text-xs ${
                  active ? "border-signal text-brand font-bold" : "text-muted border-transparent"
                }`}
              >
                <TabIcon kind={tab.key} />
                {tab.label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
