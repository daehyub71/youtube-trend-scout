"use client";

import type { ReactNode } from "react";
import { useState } from "react";

/**
 * 「표로 보기」 토글. 표는 평소 화면 읽기 도구(sr-only)로만 있고, 누르면 눈에 보인다.
 *
 * @param props.table 그래프와 같은 숫자를 담은 표.
 */
export function TableToggle({ table }: { table: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <div>
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="text-sm font-bold text-teal underline underline-offset-4 hover:text-ink"
      >
        {open ? "표 접기" : "표로 보기"}
      </button>
      <div className={open ? "mt-3 overflow-x-auto" : "sr-only"}>{table}</div>
    </div>
  );
}
