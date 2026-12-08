/**
 * 글자 역할 (T-141, docs/40 §1.1). 화면마다 크기·굵기를 따로 고르지 않고 역할 이름으로 쓴다.
 * 이웃 단계는 크기·굵기·색 중 둘 이상이 다르다 — 제목과 본문이 같은 17px 굵게였던 것(진단 1·2)을 막는다.
 * 문자열 전체가 파일에 있어야 Tailwind가 클래스를 만든다(조합해서 만들지 않는다)
 */
export const TYPE = {
  /** 쪽 제목(h1) — 읽는 화면 맨 위 한 번 */
  pageTitle: "text-2xl sm:text-headline font-bold",
  /** 쪽의 주인공 이름(층 화면의 "1층" 등) — 화면에 하나 */
  heroTitle: "text-display font-bold",
  /** 면(Panel) 제목(h2) */
  sectionTitle: "text-xl sm:text-2xl font-bold",
  /** 면 안 작은 묶음 제목(h3) */
  groupTitle: "font-semibold",
  /** 제목 바로 아래 한 줄 설명 */
  lead: "text-muted text-sm",
  /** 요약 숫자(층 화면 첫 면 등) */
  stat: "text-xl sm:text-2xl font-bold tabular-nums",
} as const;
