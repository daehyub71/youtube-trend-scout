import Link from "next/link";

/** 바닥글: 집계 원칙 · 출처 · 제외 요청 · 개인정보처리방침 · 이용약관 링크(DESIGN §1, N8 · API 심사 T8-8). */
export function Footer() {
  return (
    <footer className="mt-16 bg-ink text-bg">
      <div className="mx-auto flex max-w-[1200px] flex-wrap items-center justify-between gap-4 px-6 py-8 text-sm">
        <p>공개 수치로 직접 집계 · 동영상 플랫폼의 공식 순위가 아님 · 자료: YouTube Data API</p>
        <nav aria-label="바닥글" className="flex gap-5">
          <Link href="/privacy/" className="underline underline-offset-4">
            개인정보처리방침
          </Link>
          <Link href="/terms/" className="underline underline-offset-4">
            이용약관
          </Link>
          <Link href="/about/?form=exclude" className="underline underline-offset-4">
            제외 요청
          </Link>
        </nav>
      </div>
    </footer>
  );
}
