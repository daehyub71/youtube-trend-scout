import Link from "next/link";

import { getIssue, listReportIssues } from "@/lib/data";

// 주제 화면 오른쪽 칸 세 장. 왜 뜨는지 · 소재 묶음 · 유튜브 밖 신호는 아직 빈 상태로 둔다(숫자 · 글을 지어내지 않는다).
const CARDS = ["왜 뜨는지", "소재 묶음", "유튜브 밖 신호"] as const;

/**
 * 가장 최근 달(자료가 있는 호)에 이 주제의 월간호가 있으면 「최신 월간호 보기」 링크를 돌려준다.
 *
 * @param topicKey 주제 key.
 * @returns 링크 주소와 글, 없으면 null.
 */
function latestIssueLink(topicKey: string): { href: string; title: string } | null {
  const issues = listReportIssues();
  if (issues.length === 0) return null;
  const month = issues[0].month;
  const entry = issues.find((item) => item.month === month && item.topic === topicKey);
  if (!entry) return null;
  return { href: `/reports/${entry.month}/${entry.topic}/`, title: getIssue(entry.month, entry.topic).title };
}

/**
 * 주제 화면 오른쪽 빈 카드 세 장. 서버에서 그린다. 최신 월간호에 이 주제가 있으면 링크를 먼저 보인다.
 *
 * @param props.topicKey 주제 key(없으면 링크를 보이지 않는다).
 */
export function TopicAside({ topicKey }: { topicKey?: string }) {
  const link = topicKey ? latestIssueLink(topicKey) : null;
  return (
    <div className="flex flex-col gap-4">
      {link ? (
        <Link
          href={link.href}
          className="rounded-2xl border border-line bg-surface p-5 text-sm font-bold text-teal hover:text-ink"
        >
          최신 월간호 보기 →
          <span className="mt-1 block text-xs font-normal text-muted">{link.title}</span>
        </Link>
      ) : null}
      {CARDS.map((title) => (
        <section key={title} className="rounded-2xl border border-line bg-surface p-5">
          <h2 className="font-serif text-lg font-bold text-ink">{title}</h2>
          <p className="mt-2 text-sm text-muted">이번 주 내용을 준비하고 있습니다</p>
        </section>
      ))}
    </div>
  );
}
