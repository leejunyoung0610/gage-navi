import Link from "next/link";

import { PAGE_MAIN, PANEL, TYPE } from "@/components/ui";
import { formatDate } from "@/lib/format";
import {
  CORRECTION_CONTACT_TEXT,
  OPERATOR_NAME,
  OPERATOR_TEXT,
  REPOSITORY_TEXT,
  REPOSITORY_URL,
  TERMS_ARTICLES,
  TERMS_PENDING,
  otherContactText,
  type TermsPending,
} from "@/lib/terms";

/** 이용약관 본문 (T-105). 정하지 않은 값(`null`)의 줄은 그리지 않는다 */
export function TermsBody({
  pending = TERMS_PENDING,
  operatorName = OPERATOR_NAME,
}: {
  pending?: TermsPending;
  operatorName?: string | null;
}) {
  return (
    <main className={PAGE_MAIN}>
      <div className={`${PANEL} space-y-8`}>
        <header className="space-y-2">
          <h1 className={TYPE.pageTitle}>이용약관</h1>
          {pending.effectiveDate ? (
            <p className="text-muted text-sm">시행일: {formatDate(pending.effectiveDate)}</p>
          ) : null}
        </header>
        <ol className="space-y-6">
          {TERMS_ARTICLES.map((article, index) => (
            <li key={article.id}>
              <section aria-labelledby={`terms-${article.id}`} className="space-y-2">
                <h2 id={`terms-${article.id}`} className="text-xl font-bold">
                  제{index + 1}조 {article.title}
                </h2>
                {article.paragraphs.map((text) => (
                  <p key={text}>{text}</p>
                ))}
                {article.link ? (
                  <p>
                    <Link
                      href={article.link.href}
                      className="min-h-touch inline-flex items-center underline"
                    >
                      {article.link.label}
                    </Link>
                  </p>
                ) : null}
              </section>
            </li>
          ))}
        </ol>
        <section aria-labelledby="terms-operator" className="space-y-2">
          <h2 id="terms-operator" className="text-xl font-bold">
            운영자와 연락 방법
          </h2>
          <p>
            {OPERATOR_TEXT}
            {operatorName ? ` 운영자: ${operatorName}` : ""}
          </p>
          <p>
            {REPOSITORY_TEXT}{" "}
            <a
              href={REPOSITORY_URL}
              className="min-h-touch inline-flex items-center break-all underline"
            >
              {REPOSITORY_URL}
            </a>
          </p>
          <p>{CORRECTION_CONTACT_TEXT}</p>
          {pending.email ? <p>{otherContactText(pending.email)}</p> : null}
        </section>
      </div>
    </main>
  );
}
