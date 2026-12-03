/**
 * 공유 미리보기 (docs/40 §12, T-107).
 *
 * 페이지마다 title·description, OG 이미지는 정적 2장(홈용·층 페이지 공통용 — 글자·상호·주소·숫자 없음).
 * 이미지는 `scripts/make-og.mjs`로 만든다. 설명에 평가적 표현·상호·예측 숫자를 넣지 않는다(docs/40 §6)
 */
import type { Metadata } from "next";

export const SITE_NAME = "가게내비";

/** 자리 이력 기능의 설명 문구 (docs/00 §8 — 이름은 우산 이름, 기능마다 설명 문구를 붙인다. T-117) */
export const SITE_TAGLINE = "도장 찍기 전에 보는 자리 이력";

/** 홈 기본 제목. 하위 페이지는 "%s | 가게내비" 틀 */
export const HOME_TITLE = `${SITE_NAME}: ${SITE_TAGLINE}`;

export const HOME_DESCRIPTION =
  "서울 식품 업소 인허가 공공데이터로 그 층의 가게 이력과, 비슷한 이력의 자리에서 새로 연 가게가 3년 안에 문을 닫은 비율을 보여 드려요.";

/** 정적 OG 이미지 (1200×630, `public/og`) */
export const OG_IMAGES = {
  home: "/og/home.png",
  floor: "/og/floor.png",
} as const;

type ShareInput = {
  /** 페이지 제목(사이트 이름 없이). 홈은 `null` → HOME_TITLE(루트 레이아웃의 기본 제목) */
  title: string | null;
  description: string;
  image: keyof typeof OG_IMAGES;
};

/** title·description과 openGraph·twitter 메타. 이미지 URL은 루트 레이아웃의 `metadataBase`로 절대 주소가 된다 */
export function shareMetadata({ title, description, image }: ShareInput): Metadata {
  const shareTitle = title === null ? HOME_TITLE : `${title} | ${SITE_NAME}`;
  const images = [{ url: OG_IMAGES[image], width: 1200, height: 630, alt: SITE_NAME }];
  return {
    ...(title === null ? {} : { title }),
    description,
    openGraph: {
      type: "website",
      siteName: SITE_NAME,
      locale: "ko_KR",
      title: shareTitle,
      description,
      images,
    },
    twitter: { card: "summary_large_image", title: shareTitle, description, images },
  };
}

/**
 * OG 이미지 절대 주소의 기준. `SITE_URL`이 http(s) 주소면 그 값, 아니면 `undefined`
 * (Next.js가 로컬·Vercel 기본값을 쓴다). 색인 여부와 상관없이 쓴다
 */
export function metadataBase(): URL | undefined {
  const value = process.env.SITE_URL?.trim();
  if (!value) return undefined;
  try {
    const url = new URL(value);
    return url.protocol === "https:" || url.protocol === "http:" ? url : undefined;
  } catch {
    return undefined;
  }
}
