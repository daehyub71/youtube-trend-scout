"use client";

import { useState } from "react";

/**
 * 「주소 복사」 단추. 현재 쪽 주소를 클립보드에 넣고 잠시 알린다.
 */
export function CopyLinkButton() {
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(window.location.href);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  }

  return (
    <button
      type="button"
      onClick={copy}
      className="rounded-full border-[1.5px] border-ink bg-surface px-5 py-3 text-[15px] font-bold text-ink hover:bg-bg"
    >
      {copied ? "주소를 복사했습니다" : "주소 복사"}
    </button>
  );
}
