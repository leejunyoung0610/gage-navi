import Link from "next/link";

import { formatDate } from "@/lib/format";
import { TERMS_ARTICLES, TERMS_PENDING, type TermsPending } from "@/lib/terms";

/** 이용약관 본문 (T-105). 정하지 않은 값(`null`)의 줄은 그리지 않는다 */
export function TermsBody({ pending = TERMS_PENDING }: { pending?: TermsPending }) {
  return (
    <main className="max-w-page mx-auto space-y-8 px-4 py-8">
      <header className="space-y-2">
        <h1 className="text-xl font-bold">이용약관</h1>
        {pending.effectiveDate ? (
          <p className="text-muted text-sm">시행일: {formatDate(pending.effectiveDate)}</p>
        ) : null}
      </header>
      <ol className="space-y-6">
        {TERMS_ARTICLES.map((article, index) => (
          <li key={article.id}>
            <section aria-labelledby={`terms-${article.id}`} className="space-y-2">
              <h2 id={`terms-${article.id}`} className="font-bold">
                제{index + 1}조 {article.title}
              </h2>
              {article.paragraphs.map((text) => (
                <p key={text}>{text}</p>
              ))}
              {article.id === "change" && pending.changeNotice ? (
                <p>{pending.changeNotice}</p>
              ) : null}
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
      {pending.operator || pending.contact ? (
        <section aria-labelledby="terms-operator" className="space-y-1">
          <h2 id="terms-operator" className="font-bold">
            운영자
          </h2>
          {pending.operator ? <p>{pending.operator}</p> : null}
          {pending.contact ? <p>연락 방법: {pending.contact}</p> : null}
        </section>
      ) : null}
    </main>
  );
}
