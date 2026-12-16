import type { ReactNode } from "react";

/** 표식 종류: close 접전(청록) · pending 준비 중 · asof 집계 시각(자홍 계열). */
export type BadgeVariant = "close" | "pending" | "asof";

const STYLE: Record<BadgeVariant, string> = {
  close: "bg-teal-soft text-teal",
  pending: "bg-lavender-soft text-ink",
  asof: "bg-pink-soft text-accent",
};

/**
 * 짧은 표식.
 *
 * @param props.variant 표식 종류.
 */
export function Badge({ variant, children }: { variant: BadgeVariant; children: ReactNode }) {
  return <span className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-bold ${STYLE[variant]}`}>{children}</span>;
}
