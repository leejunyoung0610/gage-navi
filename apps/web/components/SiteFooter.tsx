import Link from "next/link";

import { SITE_NAME } from "@/lib/share";

// docs/40 §3: 데이터 출처(공고 기관은 정책자금 모듈 재개 때, ADR-030), 방법론 링크, 대행·수수료 없음, 정정 요청 안내, 개인정보 안내, 이용약관(T-105)
// (T-141) 안내 글과 링크를 나눠 묶는다 — 링크 세 개는 한 줄, 글은 한 묶음. 한 줄씩 띄워 쌓으면 푸터가 본문만큼 길었다
const LINKS = [
  { href: "/methodology", label: "데이터와 계산 방법 보기" },
  { href: "/privacy", label: "개인정보 안내" },
  { href: "/terms", label: "이용약관" },
] as const;

export function SiteFooter() {
  return (
    <footer className="border-line text-muted mt-8 border-t">
      <div className="max-w-page mx-auto px-5 py-8 text-sm sm:px-4">
        <p className="text-ink font-bold">{SITE_NAME}</p>
        <div className="mt-2 space-y-1">
          <p>데이터 출처: 행정안전부 인허가 데이터</p>
          <p>가게내비는 신청을 대행하거나 수수료를 받지 않아요.</p>
          <p>
            자리 이력 정보가 잘못됐다면 그 화면의 &ldquo;정보가 잘못됐나요?&rdquo;로 알려 주세요.
          </p>
        </div>
        <ul className="-mx-2 mt-3 flex flex-wrap">
          {LINKS.map((link) => (
            <li key={link.href}>
              <Link
                href={link.href}
                className="text-ink hover:text-brand-hover min-h-touch inline-flex items-center px-2 underline underline-offset-4"
              >
                {link.label}
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </footer>
  );
}
