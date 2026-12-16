import type { ReactNode } from "react";

/**
 * 구역 제목(명조) · 설명 · 오른쪽 동작 칸.
 *
 * @param props.title 제목.
 * @param props.id 제목 요소 id(구역 연결용).
 */
export function SectionHeader({
  title,
  id,
  description,
  action,
}: {
  title: string;
  id?: string;
  description?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div>
        <h2 id={id} className="font-serif text-2xl font-bold text-ink">
          {title}
        </h2>
        {description ? <p className="mt-1 text-sm text-muted">{description}</p> : null}
      </div>
      {action}
    </div>
  );
}
