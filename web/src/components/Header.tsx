"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";

/** 머리 메뉴 항목. key 는 활성 밑줄을 고를 때 쓴다. */
const NAV = [
  { key: "topics", label: "주제", href: "/topics/" },
  { key: "episodes", label: "TOP10 편", href: "/episodes/" },
  { key: "reports", label: "주간 리포트", href: "/reports/" },
  { key: "about", label: "안내", href: "/about/" },
] as const;

export type NavKey = (typeof NAV)[number]["key"];

/** 주소에서 메뉴 key 를 찾는다(없으면 null). */
function navKeyFromPath(pathname: string | null): NavKey | null {
  if (!pathname) return null;
  const hit = NAV.find((item) => pathname.startsWith(item.href));
  return hit ? hit.key : null;
}

/** 레이더 표식: 겹친 고리 두 개 + 가운데 신호점(CSS 로 그린다). */
function RadarMark() {
  return (
    <span aria-hidden="true" className="relative inline-block h-7 w-7 shrink-0 rounded-full border-2 border-accent">
      <span className="absolute inset-1 rounded-full border border-accent/60" />
      <span className="absolute left-1/2 top-1/2 h-1.5 w-1.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-accent" />
      <span className="absolute right-0 top-0 h-1.5 w-1.5 rounded-full bg-pink" />
    </span>
  );
}

/**
 * 머리 메뉴. 휴대폰 폭(480px 이하)에서는 ☰ 단추로 펼친다.
 *
 * @param props.active 활성 메뉴 key. 없으면 주소로 정한다.
 */
export function Header({ active }: { active?: NavKey | null }) {
  const [open, setOpen] = useState(false);
  const pathname = usePathname();
  const current = active ?? navKeyFromPath(pathname);

  return (
    <header className="border-b border-line bg-surface">
      <div className="mx-auto flex max-w-[1200px] flex-wrap items-center gap-x-6 gap-y-3 px-6 py-4">
        <Link href="/" className="flex items-center gap-2 font-serif text-lg font-bold text-ink">
          <RadarMark />
          <span>채널 레이더</span>
        </Link>
        <button
          type="button"
          aria-expanded={open}
          aria-controls="site-nav"
          onClick={() => setOpen((v) => !v)}
          className="ml-auto rounded-full border border-line px-3 py-1.5 text-sm min-[481px]:hidden"
        >
          ☰ 메뉴
        </button>
        <nav
          id="site-nav"
          aria-label="주 메뉴"
          className={`${open ? "flex" : "hidden"} w-full flex-col gap-3 min-[481px]:flex min-[481px]:w-auto min-[481px]:flex-row min-[481px]:gap-5`}
        >
          {NAV.map((item) => {
            const isActive = current === item.key;
            return (
              <Link
                key={item.key}
                href={item.href}
                aria-current={isActive ? "page" : undefined}
                className={`text-sm font-medium ${isActive ? "border-b-2 border-accent pb-0.5 text-ink" : "text-muted"}`}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>
        <form action="/topics/" method="get" role="search" className="flex w-full items-center gap-2 min-[481px]:ml-auto min-[481px]:w-auto">
          <label htmlFor="site-search" className="sr-only">
            주제 · 채널 이름 검색
          </label>
          <input
            id="site-search"
            name="q"
            type="search"
            placeholder="주제 · 채널 검색"
            className="w-full rounded-full border border-line bg-bg px-4 py-1.5 text-sm min-[481px]:w-52"
          />
          <button type="submit" className="shrink-0 whitespace-nowrap rounded-full bg-ink px-4 py-1.5 text-sm font-bold text-bg">
            검색
          </button>
        </form>
      </div>
    </header>
  );
}
