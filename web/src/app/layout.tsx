import type { Metadata } from "next";
import { Noto_Sans_KR, Noto_Serif_KR } from "next/font/google";
import type { ReactNode } from "react";

import { Footer } from "@/components/Footer";
import { Header } from "@/components/Header";

import "./globals.css";

// 본문은 고딕, 제목은 명조(DESIGN §4). preload 는 끄고 교체 표시(swap)를 쓴다.
const notoSansKr = Noto_Sans_KR({
  weight: ["400", "500", "700", "800"],
  subsets: ["latin"],
  variable: "--font-noto-sans-kr",
  display: "swap",
  preload: false,
});

const notoSerifKr = Noto_Serif_KR({
  weight: ["600", "700"],
  subsets: ["latin"],
  variable: "--font-noto-serif-kr",
  display: "swap",
  preload: false,
});

export const metadata: Metadata = {
  title: "채널 레이더",
  description: "요즘 뜨는 유튜브 채널을 공개 수치로 직접 집계해 주제별로 보여 줍니다.",
};

/** 루트 레이아웃: 한국어 문서 셸 · 머리 메뉴 · 바닥글. 쪽 내용은 children 이 맡는다. */
export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="ko" className={`${notoSansKr.variable} ${notoSerifKr.variable}`}>
      <body className="font-sans antialiased">
        <Header />
        <main>{children}</main>
        <Footer />
      </body>
    </html>
  );
}
