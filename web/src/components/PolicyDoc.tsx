import type { ReactNode } from "react";

/** 정책 문서 한 절(제목 + 본문 줄). */
export type PolicySection = {
  title: string;
  items: ReactNode[];
};

type Props = {
  /** 문서 제목(한국어). */
  title: string;
  /** 영어 제목. */
  titleEn: string;
  /** 시행일(YYYY-MM-DD). */
  effective: string;
  ko: PolicySection[];
  en: PolicySection[];
};

/** 절 묶음 하나(언어별). */
function Sections({ sections, lang }: { sections: PolicySection[]; lang: "ko" | "en" }) {
  return (
    <div lang={lang} className="flex flex-col gap-5">
      {sections.map((s) => (
        <section key={s.title} className="flex flex-col gap-2">
          <h3 className="font-serif text-lg font-bold text-ink">{s.title}</h3>
          <ul className="flex list-disc flex-col gap-1.5 pl-5 text-sm leading-relaxed text-ink">
            {s.items.map((item, i) => (
              <li key={i}>{item}</li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

/**
 * 개인정보처리방침 · 이용약관 공용 틀 — 안내 페이지의 방침 상자(DESIGN 합의 화면) 모양을 그대로 쓰고,
 * 한국어 본문 뒤에 같은 내용의 영어 본문을 둔다(API 심사용).
 */
export function PolicyDoc({ title, titleEn, effective, ko, en }: Props) {
  return (
    <>
      <section className="border-b border-line bg-surface">
        <div className="mx-auto max-w-[1200px] px-6 py-10">
          <h1 className="font-serif text-3xl font-bold text-ink">{title}</h1>
          <p className="mt-2 text-muted">
            {titleEn} · 시행일 Effective date: {effective}
          </p>
        </div>
      </section>
      <div className="mx-auto flex max-w-[1200px] flex-col gap-8 px-6 py-10">
        <article
          aria-label={title}
          className="flex flex-col gap-4 rounded-[18px] border border-line bg-surface p-6"
        >
          <Sections sections={ko} lang="ko" />
        </article>
        <article
          aria-label={titleEn}
          className="flex flex-col gap-4 rounded-[18px] border border-line bg-surface p-6"
        >
          <h2 className="font-serif text-xl font-bold text-ink">{titleEn} (English)</h2>
          <Sections sections={en} lang="en" />
        </article>
      </div>
    </>
  );
}

/** 바깥 링크(새 창). */
export function Ext({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className="font-bold text-teal underline">
      {children}
    </a>
  );
}
