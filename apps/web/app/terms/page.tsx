import type { Metadata } from "next";

import { TermsBody } from "@/components/TermsBody";
import { SITE_NAME } from "@/lib/share";

/**
 * 이용약관 (docs/40 §2 `/terms`, T-105 초안). 문안은 `lib/terms.ts`. 사용자가 정하지 않은 값
 * (운영자·연락 방법·시행일·변경 고지)은 그 줄을 그리지 않는다. 색인하지 않는다(레이아웃 기본 noindex)
 */
export const metadata: Metadata = {
  title: "이용약관",
  description: `${SITE_NAME} 이용 조건이에요. 참고 정보이고 예측하지 않는다는 서비스 성격, 출처, 정정 요청 방법을 적었어요.`,
};

export default function TermsPage() {
  return <TermsBody />;
}
