import type { EpisodeCriteria } from "@/lib/types";

/**
 * 수락 뒤 기준 칸 3개: 선정 기준 · 대상 · 집계.
 *
 * @param props.criteria 편 기준 문구.
 * @param props.asofText 집계 시각 표기(예: 12-15 06:30).
 */
export function CriteriaCards({ criteria, asofText }: { criteria: EpisodeCriteria; asofText: string }) {
  const cards = [
    { title: "선정 기준", body: criteria.metric, sub: `제외: ${criteria.exclude}` },
    { title: "대상", body: criteria.target, sub: "본인 표현 기준" },
    { title: "집계", body: `${asofText} 집계`, sub: "자체 집계 · 공식 순위 아님" },
  ];
  return (
    <ul className="grid gap-4 md:grid-cols-3">
      {cards.map((card) => (
        <li key={card.title} className="flex flex-col gap-2 rounded-2xl border border-line bg-surface p-5">
          <span className="text-sm font-bold text-muted">{card.title}</span>
          <strong className="text-base text-ink">{card.body}</strong>
          <span className="text-sm text-muted">{card.sub}</span>
        </li>
      ))}
    </ul>
  );
}
