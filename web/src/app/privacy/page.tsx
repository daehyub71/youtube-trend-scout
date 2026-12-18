import type { Metadata } from "next";
import Link from "next/link";

import { Ext, PolicyDoc, type PolicySection } from "@/components/PolicyDoc";

export const metadata: Metadata = {
  title: "개인정보처리방침 · 채널 레이더",
};

const YT_TERMS = "https://www.youtube.com/t/terms";
const GOOGLE_PRIVACY = "https://policies.google.com/privacy";
const TURNSTILE_PRIVACY = "https://www.cloudflare.com/turnstile-privacy-policy/";

const KO: PolicySection[] = [
  {
    title: "1. YouTube API 서비스 사용",
    items: [
      "채널 레이더는 YouTube API 서비스(YouTube Data API)를 사용합니다. 공개된 채널 · 영상의 공개 정보(채널 이름 · 소개 글 · 구독자 수 · 조회수 · 영상 수, 영상 제목 · 공개일 · 길이 · 미리보기 그림 주소)만 받습니다.",
      <>
        이 사이트를 쓰면 <Ext href={YT_TERMS}>YouTube 서비스 약관</Ext>이 함께 적용됩니다. YouTube API 서비스로 처리되는 정보는{" "}
        <Ext href={GOOGLE_PRIVACY}>Google 개인정보처리방침</Ext>을 따릅니다.
      </>,
      "로그인 · 계정 연결이 없어 방문자의 YouTube 계정 정보에 접근하지 않습니다. 따라서 해제할 권한도 없습니다.",
    ],
  },
  {
    title: "2. 방문자 정보",
    items: [
      "회원 가입 · 로그인이 없고, 이 사이트는 추적용 쿠키나 방문 분석 도구를 쓰지 않습니다.",
      "미리보기 그림은 YouTube 서버에서 바로 불러옵니다. 이때 방문자의 브라우저가 YouTube(Google)에 접속하며, 그 처리는 Google 개인정보처리방침을 따릅니다.",
      "사이트를 호스팅하는 Vercel 이 보안 · 운영을 위해 접속 기록(IP 주소 등)을 남길 수 있습니다.",
    ],
  },
  {
    title: "3. 요청 폼",
    items: [
      "주제 요청 · 제외 요청 폼에 쓴 내용(요청 종류 · 주제 · 조건 · 글 · 채널 주소 · 사유)과 접수 시각을 보관합니다. 공개하지 않으며 요청을 처리하는 데만 씁니다.",
      "연락처는 받지 않습니다. 글에 이메일 · 전화번호 · 메신저 아이디를 적으면 접수되지 않습니다.",
      "남용을 막기 위해 IP 주소를 그대로 저장하지 않고, 날짜마다 바뀌는 값과 섞은 해시로 하루 접수 횟수만 셉니다. 이 기록은 이틀 안에 지워집니다.",
      <>
        봇을 막기 위해 Cloudflare Turnstile 을 씁니다(<Ext href={TURNSTILE_PRIVACY}>Turnstile 개인정보 안내</Ext>).
      </>,
    ],
  },
  {
    title: "4. 보관과 삭제",
    items: [
      "YouTube API 로 받은 통계 원자료(날짜별 구독자 · 조회수)는 30일이 지나면 지웁니다.",
      "채널 이름 · 소개 글 같은 정보는 매일 새로 받아 갱신하고, 30일 넘게 갱신되지 않은 것은 지웁니다.",
      "요청 폼의 글은 처리할 때까지 보관하고, 요청하면 지웁니다.",
    ],
  },
  {
    title: "5. 채널 제외와 연락",
    items: [
      <>
        채널을 사이트에서 빼고 싶으면 <Link href="/about/?form=exclude" className="font-bold text-teal underline">제외 요청</Link>을
        보내 주세요. 확인 뒤 다음 갱신부터 싣지 않습니다.
      </>,
      <>
        그 밖의 문의도 <Link href="/about/#request" className="font-bold text-teal underline">요청 폼</Link>으로 받습니다. 이
        사이트는 개인이 운영합니다.
      </>,
      "이 방침이 바뀌면 이 페이지에 시행일과 함께 올립니다.",
    ],
  },
];

const EN: PolicySection[] = [
  {
    title: "1. Use of YouTube API Services",
    items: [
      "Channel Radar uses YouTube API Services (YouTube Data API). It retrieves only public information about public channels and videos: channel name, description, subscriber count, view count, video count, and video title, publish date, duration and thumbnail URL.",
      <>
        By using this site you are also bound by the <Ext href={YT_TERMS}>YouTube Terms of Service</Ext>. Information processed
        through YouTube API Services is subject to the <Ext href={GOOGLE_PRIVACY}>Google Privacy Policy</Ext>.
      </>,
      "There is no sign-in or account linking, so this site never accesses visitors' YouTube account data and holds no authorization to revoke.",
    ],
  },
  {
    title: "2. Visitor information",
    items: [
      "There are no accounts or sign-ins, and this site uses no tracking cookies or analytics tools.",
      "Thumbnails are loaded directly from YouTube servers, so your browser connects to YouTube (Google), under the Google Privacy Policy.",
      "Our host, Vercel, may keep access logs (such as IP addresses) for security and operation.",
    ],
  },
  {
    title: "3. Request form",
    items: [
      "We store what you submit through the topic or exclusion request form (request type, topic, conditions, message, channel URL, reason) and the time received. It is never published and is used only to handle the request.",
      "We do not collect contact details. Messages containing an email address, phone number or messenger ID are rejected.",
      "To prevent abuse we do not store IP addresses; we count daily submissions with a hash salted per day. These records are deleted within two days.",
      <>
        We use Cloudflare Turnstile to block bots (<Ext href={TURNSTILE_PRIVACY}>Turnstile privacy addendum</Ext>).
      </>,
    ],
  },
  {
    title: "4. Retention and deletion",
    items: [
      "Raw statistics retrieved from the YouTube API (daily subscriber and view counts) are deleted after 30 days.",
      "Channel names and descriptions are refreshed daily; any that have not been refreshed for 30 days are deleted.",
      "Request form messages are kept until handled and deleted on request.",
    ],
  },
  {
    title: "5. Channel removal and contact",
    items: [
      <>
        Channel owners can ask to be removed with the{" "}
        <Link href="/about/?form=exclude" className="font-bold text-teal underline">exclusion request</Link> form; the channel is
        dropped from the next update after review.
      </>,
      <>
        For any other question, please use the{" "}
        <Link href="/about/#request" className="font-bold text-teal underline">request form</Link>. This site is run by an
        individual.
      </>,
      "Changes to this policy will be posted on this page with a new effective date.",
    ],
  },
];

/** 개인정보처리방침(한국어 + 영어). */
export default function PrivacyPage() {
  return <PolicyDoc title="개인정보처리방침" titleEn="Privacy Policy" effective="2026-12-18" ko={KO} en={EN} />;
}
