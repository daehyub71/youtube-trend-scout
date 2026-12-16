import type { ReactNode } from "react";

/**
 * 주제 배경 그림 머리. 왼쪽에 안개 덧칠을 깔고 글을 올린다(DESIGN §5).
 *
 * @param props.bg 배경 그림 주소(없으면 옅은 분홍 바탕).
 * @param props.size lg 는 큰 머리(홈), md 는 주제 · 편 머리.
 */
export function Hero({ bg, size = "md", children }: { bg: string; size?: "lg" | "md"; children: ReactNode }) {
  return (
    <section
      className={`relative overflow-hidden bg-pink-soft ${size === "lg" ? "min-h-[360px]" : "min-h-[240px]"}`}
    >
      {bg ? (
        <div
          aria-hidden="true"
          className="absolute inset-0 bg-cover bg-center"
          style={{ backgroundImage: `url(${bg})` }}
        />
      ) : null}
      <div aria-hidden="true" className="hero-fog absolute inset-0" />
      <div className="relative mx-auto flex max-w-[1200px] flex-col gap-3 px-6 py-12">{children}</div>
    </section>
  );
}
