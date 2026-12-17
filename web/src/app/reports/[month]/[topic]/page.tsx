import Link from "next/link";
import { notFound } from "next/navigation";

import { ReportIssueBody } from "@/components/report/ReportIssueBody";
import { monthText, periodText } from "@/components/report/reportModel";
import { getIssue, listChannelIds, listReportIssues } from "@/lib/data";
import { formatDate } from "@/lib/format";

// 정적 내보내기: 색인에 있고 자료가 있는 호만 미리 만든다(없는 주소는 404).
export const dynamicParams = false;

/** 빌드 때 월간호 호 목록을 만든다. 호가 아직 없으면 정적 내보내기가 경로 하나를 요구하므로 자리 주소를 하나 만들고 아래에서 404 로 보낸다. */
export function generateStaticParams() {
  const issues = listReportIssues();
  return issues.length > 0
    ? issues.map((entry) => ({ month: entry.month, topic: entry.topic }))
    : [{ month: "none", topic: "none" }];
}

/**
 * 월간호 한 호: 머리(달 · 기간 · 발행 · 안내) → 주별 화제 · 소재 묶음 · 새로 잡힌 채널 · 유튜브 밖 신호.
 *
 * @param props.params 주소의 달(YYYY-MM)과 주제 key.
 */
export default async function ReportIssuePage({ params }: { params: Promise<{ month: string; topic: string }> }) {
  const { month, topic } = await params;
  if (!listReportIssues().some((entry) => entry.month === month && entry.topic === topic)) notFound();
  const issue = getIssue(month, topic);
  const channelIds = listChannelIds();

  return (
    <>
      <section className="border-b border-line bg-pink-soft">
        <div className="mx-auto flex max-w-[1200px] flex-col gap-3 px-6 py-10">
          <nav aria-label="경로" className="text-sm text-muted">
            <Link href="/reports/" className="hover:text-ink">
              월간호
            </Link>
            {" › "}
            <span>{monthText(issue.month)}</span>
            {" › "}
            <strong className="font-bold text-ink">{issue.topic.name}</strong>
          </nav>
          <h1 className="font-serif text-3xl font-bold text-ink">{issue.title}</h1>
          <p className="text-sm text-muted">
            기간 {periodText(issue)} · 발행 {formatDate(issue.published)}
          </p>
          <p role="note" className="rounded-xl bg-lavender-soft px-4 py-3 text-sm text-ink">
            {issue.note}
          </p>
        </div>
      </section>
      <div className="mx-auto flex max-w-[1200px] flex-col gap-12 px-6 py-10">
        <ReportIssueBody issue={issue} channelIds={channelIds} />
      </div>
    </>
  );
}
