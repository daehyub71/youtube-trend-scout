import type { ButtonHTMLAttributes } from "react";

/**
 * 조건 칩. 켜짐은 남청 바탕, 꺼짐은 흰 바탕이며 aria-pressed 로 상태를 알린다(DESIGN §4 · §6).
 *
 * @param props.pressed 켜짐 여부.
 */
export function Chip({ pressed, className = "", children, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { pressed: boolean }) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      className={`rounded-full border px-3 py-1.5 text-sm font-medium ${
        pressed ? "border-ink bg-ink text-bg" : "border-line bg-surface text-ink"
      } ${className}`}
      {...rest}
    >
      {children}
    </button>
  );
}
