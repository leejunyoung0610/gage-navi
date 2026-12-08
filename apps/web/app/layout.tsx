import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";

import { SiteFooter } from "@/components/SiteFooter";
import { MobileTabBar } from "@/components/MobileTabBar";
import { SiteHeader } from "@/components/SiteHeader";
import { VisitMeasure } from "@/components/VisitMeasure";
import { pageRobots } from "@/lib/indexing";
import { COLORS } from "@/lib/tokens";
import { HOME_TITLE, metadataBase, SITE_NAME } from "@/lib/share";

import { Providers } from "./providers";

// 웹 글꼴: 저자가 배포한 Pretendard 1.3.9 variable 동적 서브셋을 고치지 않고 그대로 싣는다(ADR-032, SIL OFL 1.1 —
// 원문 public/licenses/pretendard-OFL.txt). Next가 woff2를 해시 붙은 정적 파일로 내보내고, 쓰는 글자 범위만 받는다
import "pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css";

import "./globals.css";

export const metadata: Metadata = {
  metadataBase: metadataBase(),
  title: { default: HOME_TITLE, template: `%s | ${SITE_NAME}` },
  applicationName: SITE_NAME,
  // 기본은 noindex. 색인 허용 범위(홈·방법론·기록 2건 이상 층)는 각 페이지가 덮어쓴다 (docs/40 §9)
  robots: pageRobots(false),
  // 파비콘은 앱 아이콘과 같은 그림 (docs/40 §12)
  icons: { icon: "/icons/icon-192.png", apple: "/icons/apple-touch-icon.png" },
  appleWebApp: { capable: true, title: SITE_NAME, statusBarStyle: "default" },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: COLORS.brand,
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="ko">
      <body className="text-ink bg-surface flex min-h-dvh flex-col pb-16 font-sans antialiased lg:pb-0">
        <SiteHeader />
        <div className="flex-1">
          <Providers>{children}</Providers>
        </div>
        <SiteFooter />
        {/* 모바일 하단 탭 (docs/40 §3) — 높이 4rem(h-16). 본문이 가리지 않게 body에 같은 아래 여백(pb-16), 시트는 bottom-16 */}
        <MobileTabBar />
        <VisitMeasure />
      </body>
    </html>
  );
}
