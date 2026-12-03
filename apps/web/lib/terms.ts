/**
 * 이용약관 초안 (docs/40 §2 `/terms`, docs/60 §1·§3·§7, T-105).
 *
 * - 법률 자문을 거친 문안이 아니다. 사용자가 확인하기 전에는 머지하지 않는다(🧑 T-105)
 * - 서비스 이름은 `SITE_NAME`만 쓴다(T-117에서 바뀔 수 있다). 이름 뒤 조사가 받침에 따라 바뀌지 않도록
 *   목적 조항에서 "(이하 “서비스”)"로 줄이고 그 뒤로는 "서비스"라고 쓴다
 * - 면책은 고의·중과실까지 빼는 전면 면책으로 쓰지 않는다(약관규제법 제7조). 대신 서비스 성격
 *   (참고 통계, 예측 아님 — ADR-005)을 밝힌다
 * - 확인되지 않은 값(운영자·연락 방법·시행일·변경 고지)은 지어내지 않고 `null`로 둔다.
 *   `null`인 줄은 화면에 그리지 않는다
 */
import { SITE_NAME } from "@/lib/share";

export interface TermsArticle {
  id: string;
  title: string;
  paragraphs: readonly string[];
  /** 개인정보 안내처럼 다른 화면으로 가는 링크 */
  link?: { href: string; label: string };
}

/** 사용자가 정할 값 (🧑 T-105). 정하기 전에는 `null` — 화면에 그리지 않는다 */
export interface TermsPending {
  /** 운영자 표시 */
  operator: string | null;
  /** 연락 방법 */
  contact: string | null;
  /** 시행일 `YYYY-MM-DD` */
  effectiveDate: string | null;
  /** 약관을 바꿀 때 알리는 방법과 기간 */
  changeNotice: string | null;
}

export const TERMS_PENDING: TermsPending = {
  operator: null, // TODO(🔎 T-105): 운영자 표시 — 사용자 확인 필요
  contact: null, // TODO(🔎 T-105): 연락 방법 — 사용자 확인 필요
  effectiveDate: null, // TODO(🔎 T-105): 시행일 — 사용자 확인 필요
  changeNotice: null, // TODO(🔎 T-105): 변경 고지 방법·기간 — 사용자 확인 필요
};

export const TERMS_ARTICLES: readonly TermsArticle[] = [
  {
    id: "purpose",
    title: "목적",
    paragraphs: [`이 약관은 ${SITE_NAME}(이하 “서비스”) 이용 조건과 절차를 정해요.`],
  },
  {
    id: "service",
    title: "서비스 내용",
    paragraphs: [
      "서비스는 공공데이터(행정안전부 인허가 데이터)를 정리해 건물의 층마다 거쳐 간 가게의 기록과, 비슷한 자리들의 집계 통계를 무료로 보여 줘요.",
      "서비스는 신청을 대행하거나 기관에 연락하지 않고, 수수료를 받지 않아요. 금융상품을 판매·중개하거나 업체를 연결하지 않고, 법률·세무 판단을 하지 않아요.",
      "회원 가입이 없어요.",
    ],
  },
  {
    id: "nature",
    title: "서비스 성격",
    paragraphs: [
      "화면의 기록과 통계는 공공데이터를 정리한 참고 정보예요. 집계 통계는 과거 기록을 센 값이고, 어느 자리나 가게의 앞날을 예측하지 않아요.",
      "원천 데이터에는 신고가 늦어지거나 빠진 기록이 있을 수 있어요. 화면의 날짜는 신고 기준이라 실제로 문을 열거나 닫은 날과 다를 수 있어요. 각 화면에 데이터 기준일을 함께 적어요.",
      "계약 같은 중요한 결정을 할 때는 현장, 건물 관계자, 관련 기관을 통해 함께 확인해 주세요.",
    ],
  },
  {
    id: "source",
    title: "출처 표시",
    paragraphs: [
      "인허가 기록의 출처는 행정안전부 인허가 데이터(공공데이터포털)예요. 출처와 데이터 기준일은 화면과 데이터·방법 안내에 적어요.",
    ],
    link: { href: "/methodology", label: "데이터와 계산 방법 보기" },
  },
  {
    id: "correction",
    title: "정정 요청",
    paragraphs: [
      "기록이 사실과 다르거나 권리를 침해할 우려가 있으면 그 화면의 “정보가 잘못됐나요?”로 알려 주세요.",
      "확인되면 그 기록을 화면에서 숨길 수 있어요. 요청 내용에 연락처 같은 개인정보는 적지 말아 주세요.",
      // TODO(🔎 T-115): 처리 기한은 T-115에서 사용자가 정한 뒤 이 조항과 화면 안내에 함께 적는다
    ],
  },
  {
    id: "user-duties",
    title: "이용자가 하지 말아야 할 것",
    paragraphs: [
      "짧은 시간에 지나치게 많은 요청을 보내 서비스 운영을 방해하는 일. 요청이 몰리면 잠시 이용이 제한될 수 있어요.",
      "기록에 나온 가게나 사람을 비방하거나 괴롭히는 데 쓰는 일.",
      "정정 요청에 다른 사람의 개인정보를 적거나 사실과 다른 내용을 적는 일.",
    ],
  },
  {
    id: "privacy",
    title: "개인정보",
    paragraphs: ["기기에 저장하는 값과 서버가 받는 값은 개인정보 안내에 적어요."],
    link: { href: "/privacy", label: "개인정보 안내" },
  },
  {
    id: "change",
    title: "약관 변경",
    paragraphs: ["약관을 바꾸면 바뀐 내용과 시행일을 이 화면에 적어요."],
  },
];
