"use client";

import { useState, type ReactNode } from "react";

/**
 * 「예비 채널까지 보기」 토글. 펼치면 예비 목록을 보인다.
 *
 * @param props.children 예비 채널 목록(펼칠 때만 그린다).
 */
export function ReserveToggle({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="text-sm font-bold text-teal underline underline-offset-4 hover:text-ink"
      >
        {open ? "예비 채널 접기" : "예비 채널까지 보기"}
      </button>
      {open ? children : null}
    </>
  );
}
