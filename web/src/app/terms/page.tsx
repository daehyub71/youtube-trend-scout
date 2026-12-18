import type { Metadata } from "next";
import Link from "next/link";

import { Ext, PolicyDoc, type PolicySection } from "@/components/PolicyDoc";

export const metadata: Metadata = {
  title: "이용약관 · 채널 레이더",
};

const YT_TERMS = "https://www.youtube.com/t/terms";
const GOOGLE_PRIVACY = "https://policies.google.com/privacy";

const KO: PolicySection[] = [
  {
    title: "1. 무엇을 하는 사이트인가",
    items: [
      "채널 레이더는 주제별로 요즘 뜨는 유튜브 채널을 찾아 공개 정보로 소개하는 개인 운영 사이트입니다. YouTube 나 Google 이 만들거나 보증하는 서비스가 아닙니다.",
      <>
        이 사이트를 쓰면 <Ext href={YT_TERMS}>YouTube 서비스 약관</Ext>에 동의하는 것으로 봅니다. 개인정보는{" "}
        <Link href="/privacy/" className="font-bold text-teal underline">개인정보처리방침</Link>과{" "}
        <Ext href={GOOGLE_PRIVACY}>Google 개인정보처리방침</Ext>을 따릅니다.
      </>,
    ],
  },
  {
    title: "2. 숫자와 순위",
    items: [
      "구독자 · 조회수는 YouTube Data API 로 받은 공개 수치입니다.",
      "합계 · 순위처럼 그 수치로 계산한 값은 이 사이트가 직접 집계한 것으로, 「자체 집계」와 집계 시각을 붙여 YouTube 가 낸 수치와 구분합니다. YouTube 의 공식 순위가 아닙니다.",
      "정보는 참고용이며 늦거나 틀릴 수 있습니다.",
    ],
  },
  {
    title: "3. 영상과 그림",
    items: [
      "영상을 내려받거나 다시 올리지 않습니다. 미리보기 그림은 YouTube 서버에서 불러오고, 누르면 YouTube 로 갑니다. 영상과 그림의 권리는 각 채널에 있습니다.",
      <>
        채널을 빼고 싶으면 <Link href="/about/?form=exclude" className="font-bold text-teal underline">제외 요청</Link>을 보내 주세요.
      </>,
    ],
  },
  {
    title: "4. 요청 폼",
    items: ["욕설 · 광고 · 연락처 · 남을 해치는 내용은 받지 않습니다. 자동 접수와 과도한 반복은 막습니다."],
  },
];

const EN: PolicySection[] = [
  {
    title: "1. About this site",
    items: [
      "Channel Radar is an individually run site that finds trending YouTube channels by topic and introduces them using public information. It is not made or endorsed by YouTube or Google.",
      <>
        By using this site you agree to be bound by the <Ext href={YT_TERMS}>YouTube Terms of Service</Ext>. Personal information
        is handled under our <Link href="/privacy/" className="font-bold text-teal underline">Privacy Policy</Link> and the{" "}
        <Ext href={GOOGLE_PRIVACY}>Google Privacy Policy</Ext>.
      </>,
    ],
  },
  {
    title: "2. Numbers and rankings",
    items: [
      "Subscriber and view counts are public figures retrieved through the YouTube Data API.",
      "Values calculated from them, such as totals and rankings, are generated independently by this site, not sourced directly from YouTube. They are labeled “자체 집계” (our own calculation) with the time of calculation, and are not official YouTube rankings.",
      "Information is for reference only and may be delayed or inaccurate.",
    ],
  },
  {
    title: "3. Videos and images",
    items: [
      "We never download or re-upload videos. Thumbnails are loaded from YouTube servers and link back to YouTube. All rights belong to each channel.",
      <>
        To have a channel removed, use the{" "}
        <Link href="/about/?form=exclude" className="font-bold text-teal underline">exclusion request</Link> form.
      </>,
    ],
  },
  {
    title: "4. Request form",
    items: ["Abusive, promotional, contact-sharing or harmful content is not accepted. Automated or excessive submissions are blocked."],
  },
];

/** 이용약관(한국어 + 영어). */
export default function TermsPage() {
  return <PolicyDoc title="이용약관" titleEn="Terms of Service" effective="2026-12-18" ko={KO} en={EN} />;
}
