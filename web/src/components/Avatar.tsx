"use client";

import { useState } from "react";

/**
 * 채널 아바타. 그림이 없거나 불러오지 못하면 이름 첫 글자를 그러데이션 원에 넣는다.
 *
 * @param props.src 아바타 그림 주소 또는 null.
 * @param props.name 채널 이름.
 * @param props.size 지름(px).
 */
export function Avatar({ src, name, size = 48 }: { src: string | null; name: string; size?: number }) {
  const [failed, setFailed] = useState(false);
  if (src && !failed) {
    return (
      // eslint-disable-next-line @next/next/no-img-element -- 정적 내보내기 + 외부 그림
      <img
        src={src}
        alt=""
        width={size}
        height={size}
        loading="lazy"
        referrerPolicy="no-referrer"
        onError={() => setFailed(true)}
        className="shrink-0 rounded-full bg-pink-soft"
        style={{ width: size, height: size }}
      />
    );
  }
  const initial = Array.from(name)[0] ?? "?";
  return (
    <span
      aria-hidden="true"
      className="flex shrink-0 items-center justify-center rounded-full font-bold text-white"
      style={{
        width: size,
        height: size,
        background: "linear-gradient(135deg, var(--color-accent), var(--color-teal))",
        fontSize: Math.round(size * 0.42),
      }}
    >
      {initial}
    </span>
  );
}
