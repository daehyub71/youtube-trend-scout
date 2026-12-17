import Link from "next/link";

import { monthText } from "@/components/report/reportModel";
import { getSite, listReportIssues } from "@/lib/data";
import { formatDate } from "@/lib/format";

/**
 * 월간호 목록: 달별로 묶고, 그 안에 주제 카드를 둔다(최신 달이 앞). 호가 없으면 첫 월간호 준비 중 글을 보인다.
 */
export default function ReportsPage() {
  const issues = listReportIssues();
  const topicLabel = new Map(getSite().topics.map((t) => [t.key, t.label] as const));
  const months: { month: string; entries: typeof issues }[] = [];
  for (const entry of issues) {
    const last = months[months.length - 1];
    if (last && last.month === entry.month) last.entries.push(entry);
    else months.push({ month: entry.month, entries: [entry] });
  }

  return (
    <>
      <section className="border-b border-line bg-pink-soft">
        <div className="mx-auto max-w-[1200px] px-6 py-10">
          <h1 className="font-serif text-3xl font-bold text-ink">월간호</h1>
          <p className="mt-2 text-muted">주제별 월간호 — 매달 초에 지난달 자료로 냅니다</p>
        </div>
      </section>
      <div className="mx-auto max-w-[1200px] px-6 py-10">
        {months.length === 0 ? (
          <p className="rounded-2xl border border-dashed border-pink bg-surface p-10 text-center text-lg font-bold text-ink">
            첫 월간호는 준비 중입니다
          </p>
        ) : (
          <div className="flex flex-col gap-10">
            {months.map((group) => (
              <section key={group.month} aria-labelledby={`month-${group.month}`} className="flex flex-col gap-4">
                <h2 id={`month-${group.month}`} className="font-serif text-2xl font-bold text-ink">
                  {monthText(group.month)}호
                </h2>
                <ul className="grid grid-cols-1 gap-4 md:grid-cols-2">
                  {group.entries.map((entry) => (
                    <li key={`${entry.month}-${entry.topic}`}>
                      <Link
                        href={`/reports/${entry.month}/${entry.topic}/`}
                        className="flex h-full flex-col gap-2.5 rounded-2xl border border-line bg-surface p-6 hover:border-accent"
                      >
                        <span className="text-xs text-muted">발행 {formatDate(entry.published)}</span>
                        <strong className="font-serif text-xl font-bold text-ink">{entry.title}</strong>
                        <span className="flex flex-wrap gap-2">
                          <span className="rounded-full border border-line bg-bg px-3 py-1 text-xs font-medium text-ink">
                            {topicLabel.get(entry.topic) ?? entry.name}
                          </span>
                          {entry.test ? (
                            <span className="rounded-full border border-line bg-bg px-3 py-1 text-xs font-medium text-muted">시험호</span>
                          ) : null}
                        </span>
                      </Link>
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
        )}
      </div>
    </>
  );
}
