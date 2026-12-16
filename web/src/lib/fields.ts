// 분야 색 띠(그림 없는 주제 카드). 색 값은 globals.css 의 --color-field-<분야>-from/to 에 있다(DESIGN §4).

/** 분야 키(catalog fields) 목록. */
export const FIELD_KEYS = ["outdoor", "fitness", "food", "travel", "tech", "life", "money"] as const;

/**
 * 분야 그러데이션 CSS 값. 알 수 없는 분야는 옅은 분홍으로 떨어진다.
 *
 * @param field 분야 키.
 * @returns CSS background 값.
 */
export function fieldBackground(field: string): string {
  const known = (FIELD_KEYS as readonly string[]).includes(field);
  if (!known) return "var(--color-pink-soft)";
  return `linear-gradient(135deg, var(--color-field-${field}-from), var(--color-field-${field}-to))`;
}
