import Link from "next/link";

import { Avatar } from "@/components/Avatar";
import { SectionHeader } from "@/components/SectionHeader";
import { ReportTrendChart } from "@/components/report/ReportTrendChart";
import { ReportVideoCard } from "@/components/report/ReportVideoCard";
import { hasOutsideSignals, naverReady } from "@/components/report/reportModel";
import type { MonthlyIssue } from "@/lib/types";

/**
 * 월간호 한 호의 본문: 주별 화제 → 소재 묶음 → 새로 잡힌 채널 → 유튜브 밖 신호. 빈 조각은 그리지 않는다.
 * 숫자(순위 · 조회수 · 성장)는 싣지 않는다 — 수락 전 모드.
 *
 * @param props.issue 월간호 한 호 자료.
 * @param props.channelIds 채널 상세 페이지가 있는 채널 id 목록(없으면 이름만).
 */
export function ReportIssueBody({ issue, channelIds }: { issue: MonthlyIssue; channelIds: string[] }) {
  const linkable = new Set(channelIds);
  const naver = issue.signals.naver;
  const weeksWithBuzz = issue.weeks.filter((week) => week.buzz !== null);
  const clusterWeeks = issue.weeks.filter((week) => week.clusters.length > 0);

  return (
    <section id="issue" className="flex flex-col gap-12">

      {weeksWithBuzz.length > 0 ? (
        <div className="flex flex-col gap-8">
          <SectionHeader title="주별 화제" id="issue-weeks" />
          {weeksWithBuzz.map((week) => (
            <article key={week.week} className="flex flex-col gap-4">
              <h3 className="text-base font-bold text-ink">{week.week} 주</h3>
              <p className="text-[15px] leading-relaxed text-ink">{week.buzz?.text}</p>
              {week.buzz && week.buzz.videos.length > 0 ? (
                <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
                  {week.buzz.videos.map((video) => (
                    <ReportVideoCard key={`${week.week}-${video.video_id}`} video={video} />
                  ))}
                </div>
              ) : null}
            </article>
          ))}
        </div>
      ) : null}

      {clusterWeeks.length > 0 ? (
        <div className="flex flex-col gap-4">
          <SectionHeader title="소재 묶음" id="issue-clusters" />
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            {clusterWeeks.flatMap((week) =>
              week.clusters.map((cluster, idx) => (
                <article key={`${week.week}-${idx}`} className="flex flex-col gap-3 rounded-2xl border border-line bg-surface p-5">
                  <span className="text-xs text-muted">{week.week} 주</span>
                  <strong className="text-base text-ink">{cluster.label}</strong>
                  {cluster.summary ? <p className="text-sm leading-relaxed text-muted">{cluster.summary}</p> : null}
                  <ul className="flex flex-col gap-1.5">
                    {cluster.videos.map((video) => (
                      <li key={video.video_id}>
                        <a href={video.url} target="_blank" rel="noopener noreferrer" className="text-sm text-ink hover:text-accent">
                          {video.title} →
                        </a>
                      </li>
                    ))}
                  </ul>
                </article>
              )),
            )}
          </div>
        </div>
      ) : null}

      {issue.new_channels.length > 0 ? (
        <div className="flex flex-col gap-3">
          <h3 className="text-base font-bold text-ink">새로 잡힌 채널</h3>
          <ul className="flex flex-wrap gap-4">
            {issue.new_channels.map((channel) => {
              const body = (
                <>
                  <Avatar src={channel.avatar_url} name={channel.title} size={44} />
                  <span className="text-sm text-ink">{channel.title}</span>
                </>
              );
              return (
                <li key={channel.channel_id}>
                  {linkable.has(channel.channel_id) ? (
                    <Link href={`/channels/${channel.channel_id}/`} className="flex items-center gap-2.5 hover:text-accent">
                      {body}
                    </Link>
                  ) : (
                    <span className="flex items-center gap-2.5">{body}</span>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      ) : null}

      {hasOutsideSignals(issue.signals) ? (
        <div className="flex flex-col gap-4">
          <h3 className="text-base font-bold text-ink">유튜브 밖 신호</h3>
          {naver ? (
            <div className="flex flex-col gap-3 rounded-2xl border border-line bg-surface p-5">
              <div className="flex flex-wrap justify-between gap-2">
                <strong className="text-base text-ink">「{naver.keyword}」 검색어 추이</strong>
                <span className="text-xs text-muted">출처: {naver.source}</span>
              </div>
              {naverReady(naver) ? (
                <ReportTrendChart signal={naver} />
              ) : (
                <p className="text-sm text-muted">추이 점이 아직 부족합니다</p>
              )}
            </div>
          ) : null}
          {issue.signals.news.length > 0 ? (
            <ul className="flex flex-col gap-2 rounded-2xl border border-line bg-surface p-5">
              {issue.signals.news.map((item) => (
                <li key={item.url} className="flex flex-wrap items-baseline gap-x-2 text-sm">
                  <a href={item.url} target="_blank" rel="noopener noreferrer" className="font-bold text-ink hover:text-accent">
                    {item.title}
                  </a>
                  <span className="text-xs text-muted">
                    {item.source} · {item.published}
                  </span>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
