/**
 * 이용약관 초안 (docs/40 §2 `/terms`, docs/60 §1·§3·§7·§8, T-105).
 *
 * - 법률 자문을 거친 문안이 아니다. 사용자가 확인하기 전에는 머지하지 않는다(🧑 T-105)
 * - 서비스 이름은 `SITE_NAME`만 쓴다(T-117에서 바뀔 수 있다). 이름 뒤 조사가 받침에 따라 바뀌지 않도록
 *   목적 조항에서 "(이하 “서비스”)"로 줄이고 그 뒤로는 "서비스"라고 쓴다
 * - 면책은 고의·중과실까지 빼는 전면 면책으로 쓰지 않는다(약관규제법 제7조). 대신 서비스 성격
 *   (참고 통계, 예측 아님 — ADR-005)을 밝힌다
 * - 확인되지 않은 값은 지어내지 않고 `null`로 둔다. `null`인 줄은 화면에 그리지 않는다.
 *   Gate 1 전에 `TERMS_PENDING`에 `null`이 없어야 한다(docs/50 §7, T-037)
 */
import { SITE_NAME } from "@/lib/share";

export interface TermsArticle {
  id: string;
  title: string;
  paragraphs: readonly string[];
  /** 다른 화면으로 가는 링크 */
  link?: { href: string; label: string };
}

/** Gate 1 전에 채울 값 (docs/60 §8). 정하기 전에는 `null` — 화면에 그리지 않는다 */
export interface TermsPending {
  /** 서비스 전용 이메일 (그 밖의 문의 — 권리 침해 신고, 장애 등) */
  email: string | null;
  /** 시행일 `YYYY-MM-DD` = Gate 1 공개일 (2026-12-03 사용자 결정) */
  effectiveDate: string | null;
}

export const TERMS_PENDING: TermsPending = {
  email: null, // TODO(🔎 T-105): 서비스 전용 이메일 주소 — 사용자 확인 필요
  effectiveDate: null, // TODO(🔎 T-037): Gate 1 공개일로 채운다
};

/** 운영자 실명 — 넣기로 하면 채운다(선택, 2026-12-03 사용자 결정 — 지금은 넣지 않는다) */
export const OPERATOR_NAME: string | null = null;

/** 공개 저장소 (2026-12-03 사용자 제공) */
export const REPOSITORY_URL = "https://github.com/leejunyoung0610/gage-navi";

export const OPERATOR_TEXT = "개인이 운영하는 서비스예요.";
export const REPOSITORY_TEXT = "계산 코드는 공개돼 있어요.";
export const CORRECTION_CONTACT_TEXT =
  "기록이 잘못됐다면 그 화면의 “정보가 잘못됐나요?”로 알려 주세요.";

/** 그 밖의 문의 줄 — 이메일이 정해진 뒤에만 그린다 */
export function otherContactText(email: string): string {
  return `그 밖의 문의(권리 침해 신고, 장애 등)는 서비스 전용 이메일 ${email}로 보내 주세요.`;
}

/** 변경 고지 (2026-12-03 사용자 결정, docs/60 §8) */
export const CHANGE_NOTICE_TEXT =
  "약관을 바꿀 때는 시행 7일 전부터 이 화면에 바뀐 내용, 시행일, 바꾸는 이유를 알려요. 이용자에게 불리한 변경은 30일 전부터 알려요. 바뀌기 전과 바뀐 뒤의 내용을 나란히 보여 줘요.";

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
      "서비스는 공공데이터(행정안전부 인허가 데이터)를 정리해 건물의 층마다 거쳐 간 가게의 기록과, 그 기록을 모아 센 통계(비슷한 자리, 구, 업종별)를 무료로 보여 줘요.",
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
      // 처리 기한·결과 통지: docs/60 §3 (2026-12-03 사용자 결정, T-115). 시트 안내(CorrectionSheet)와 같은 뜻
      "요청은 받은 날부터 7일 안에 처리하는 것을 목표로 해요. 확인되면 그 기록을 화면에서 숨길 수 있어요.",
      "“정보가 잘못됐나요?”로 보낸 요청은 연락처를 받지 않아서 처리 결과를 따로 알려 드리지 못해요. 숨기기로 하면 그 기록이 화면에서 사라지고, 숨기지 않기로 하면 그대로 보여요. 요청 내용에 연락처 같은 개인정보는 적지 말아 주세요.",
      "답을 받아야 하는 권리 침해 신고는 아래 ‘운영자와 연락 방법’의 서비스 전용 이메일로 보내 주세요.",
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
    paragraphs: [CHANGE_NOTICE_TEXT],
  },
  {
    id: "service-change",
    title: "서비스 변경·중단",
    paragraphs: [
      "데이터 갱신이나 운영 사정으로 서비스의 일부가 바뀌거나 멈출 수 있어요.",
      "서비스를 끝내기로 하면 끝내는 날 30일 전부터 이 화면에 알려요.",
    ],
  },
];
