import Link from "next/link";

/** 조건 칩 한 개: 글 · 주소(조건을 붙인 주제 화면). */
export interface ConditionChipItem {
  label: string;
  href: string;
}

/**
 * 조건 칩 줄. 누르면 조건이 붙은 주제 화면으로 간다(서버 렌더링 링크).
 *
 * @param props.items 칩 목록. 비어 있으면 아무것도 그리지 않는다.
 */
export function ConditionChips({ items }: { items: ConditionChipItem[] }) {
  if (items.length === 0) return null;
  return (
    <ul className="flex flex-wrap gap-2 text-sm">
      {items.map((item) => (
        <li key={`${item.href}-${item.label}`}>
          <Link
            href={item.href}
            className="inline-flex whitespace-nowrap rounded-full border border-line bg-surface px-4 py-2 font-medium text-ink hover:border-pink"
          >
            {item.label}
          </Link>
        </li>
      ))}
    </ul>
  );
}
