import Link from "next/link";
import { Suspense } from "react";

import { RequestForm } from "@/components/about/RequestForm";

/** 안내 카드 4개(UiAbout 문구). */
const INFO = [
  {
    title: "어떻게 모으나요",
    body: "주제별 검색어로 채널을 찾고, 숫자(구독자 · 조회수)는 YouTube Data API로 매일 받습니다. 순위는 공개 수치로 직접 계산한 것으로 공식 순위가 아닙니다.",
  },
  {
    title: "사람에 관한 표시",
    body: "성별 · 연령대 · 구성은 채널이 소개 글이나 영상 제목에서 직접 밝힌 표현만 근거와 함께 싣습니다. AI로 추정하지 않습니다.",
  },
  {
    title: "영상과 미리보기 그림",
    body: "영상을 내려받지 않습니다. 미리보기 그림은 유튜브 서버에서 불러오고, 누르면 유튜브로 갑니다.",
  },
  {
    title: "개인정보처리방침",
    body: "이 사이트는 로그인이 없고 연락처를 받지 않습니다. 요청 폼의 글은 공개하지 않으며, 남용을 막는 데 필요한 정보만 짧게 보관합니다.",
  },
] as const;

/**
 * 안내 · 개인정보처리방침 · 주제 · 제외 요청 폼.
 * 요청 주소는 빌드 때 NEXT_PUBLIC_REQUEST_URL, Turnstile 사이트 키는 NEXT_PUBLIC_TURNSTILE_SITE_KEY 에서 읽는다(없으면 폼이 준비 중으로 막힌다).
 */
export default function AboutPage() {
  const endpoint = process.env.NEXT_PUBLIC_REQUEST_URL || undefined;
  const siteKey = process.env.NEXT_PUBLIC_TURNSTILE_SITE_KEY || undefined;
  return (
    <>
      <section className="border-b border-line bg-surface">
        <div className="mx-auto max-w-[1200px] px-6 py-10">
          <h1 className="font-serif text-3xl font-bold text-ink">안내</h1>
          <p className="mt-2 text-muted">어떻게 모으고, 무엇을 싣지 않는지 적어 둡니다.</p>
          <section aria-labelledby="intent-title" className="mt-6 max-w-[760px] rounded-[18px] border border-line bg-bg p-5">
            <h2 id="intent-title" className="font-serif text-lg font-bold text-ink">
              왜 만들었나요
            </h2>
            <p className="mt-2 text-sm leading-relaxed text-muted">
              관심 있는 주제인데도 유튜브 추천에는 좀처럼 뜨지 않는 채널이 있습니다. 추천은 이미 본 것과 비슷한 영상을 먼저
              보여 주기 때문입니다. 채널 레이더는 관심 분야에서 유튜브가 제안해 주지는 않지만 놓치고 있는 채널이 없는지,
              추천 피드 바깥에서 주제와 조건으로 한 번 더 살펴보려고 만들었습니다.
            </p>
          </section>
        </div>
      </section>

      <div className="mx-auto grid max-w-[1200px] gap-8 px-6 py-10 lg:grid-cols-[1.1fr_1fr]">
        <div className="grid gap-4 sm:grid-cols-2">
          {INFO.map((card) => (
            <article key={card.title} className="flex flex-col gap-2 rounded-[18px] border border-line bg-surface p-5">
              <h2 className="font-serif text-lg font-bold text-ink">{card.title}</h2>
              <p className="text-sm leading-relaxed text-muted">{card.body}</p>
            </article>
          ))}
        </div>

        <section id="request" aria-labelledby="request-title" className="flex flex-col gap-4">
          <h2 id="request-title" className="font-serif text-xl font-bold text-ink">
            보고 싶은 주제가 있나요?
          </h2>
          <Suspense fallback={null}>
            <RequestForm endpoint={endpoint} siteKey={siteKey} />
          </Suspense>
        </section>
      </div>

      <section id="privacy" aria-labelledby="privacy-title" className="mx-auto max-w-[1200px] px-6 pb-14">
        <div className="flex flex-col gap-4 rounded-[18px] border border-line bg-surface p-6 text-sm leading-relaxed text-ink">
          <h2 id="privacy-title" className="font-serif text-xl font-bold">
            개인정보처리방침
          </h2>
          <ul className="flex list-disc flex-col gap-2 pl-5">
            <li>이 사이트는 로그인을 받지 않습니다.</li>
            <li>연락처(이메일 · 전화 등)를 받지 않습니다. 요청 글에 연락처를 적지 말아 주세요.</li>
            <li>주제 · 제외 요청 글은 공개하지 않습니다. 남용을 막는 데 필요한 정보만 짧게 보관합니다.</li>
            <li>채널 수치는 YouTube Data API로 받습니다. 이 사이트는 유튜브 API 서비스 약관과 구글 개인정보처리방침을 따릅니다.</li>
          </ul>
          <p>
            관련 약관:{" "}
            <a href="https://www.youtube.com/t/terms" target="_blank" rel="noopener noreferrer" className="font-bold text-teal underline">
              YouTube 서비스 약관
            </a>
            {" · "}
            <a href="https://policies.google.com/privacy" target="_blank" rel="noopener noreferrer" className="font-bold text-teal underline">
              Google 개인정보처리방침
            </a>
            {" · "}
            <Link href="/privacy/" className="font-bold text-teal underline">
              개인정보처리방침 전문
            </Link>
            {" · "}
            <Link href="/terms/" className="font-bold text-teal underline">
              이용약관
            </Link>
          </p>
        </div>
      </section>
    </>
  );
}
