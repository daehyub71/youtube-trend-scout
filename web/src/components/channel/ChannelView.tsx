import Link from "next/link";
import { Fragment } from "react";

import { Avatar } from "@/components/Avatar";
import { SelfTag } from "@/components/SelfTag";
import { RecentVideosChart } from "@/components/channel/RecentVideosChart";
import { SubscriberChart } from "@/components/channel/SubscriberChart";
import {
  fourthStat,
  isLongFocused,
  isRankedChannel,
} from "@/components/channel/channelStats";
import { compactCount, formatDate, formatNumber } from "@/lib/format";
import { thumbUrl } from "@/lib/thumb";
import type { ChannelFile, SiteIndex } from "@/lib/types";
import { stripRanking } from "@/components/episode/episodeModel";

/** 숫자 칸 하나. */
function StatCard({ label, value, sub }: { label: string; value: string; sub: string }) {
  return (
    <div className="flex flex-col gap-1.5 rounded-2xl border border-line bg-surface p-5">
      <span className="text-sm text-muted">{label}</span>
      <strong className="tnum text-2xl font-extrabold text-ink md:text-[28px]">{value}</strong>
      <span className="text-xs text-muted">{sub}</span>
    </div>
  );
}

/**
 * 채널 상세 화면. 수락 전 · 뒤는 채널 자료에 업로드 주기 키가 있는지와 공개 스위치로 정한다.
 * 증가량 · 성장 값은 싣지 않는다.
 *
 * @param props.site 사이트 색인.
 * @param props.channel 채널 자료.
 */
export function ChannelView({ site, channel: raw }: { site: SiteIndex; channel: ChannelFile }) {
  const ranked = isRankedChannel(site.ranking_public, raw);
  // 수락 전에는 순위 관련 키를 떼고 그린다.
  const channel = ranked ? raw : (stripRanking(raw) as ChannelFile);
  const dateText = formatDate(site.asof);
  const topicLabels = channel.topics.map((key) => site.topics.find((t) => t.key === key)?.label ?? key);
  const fourth = fourthStat(channel, ranked);
  const longFocus = isLongFocused(channel);
  const evidence = channel.attributes.map((a) => a.evidence).filter(Boolean).join(" · ");
  const firstMonth = channel.first_video_at ? formatDate(channel.first_video_at).slice(0, 7) : null;

  return (
    <>
      <section
        className="px-6 py-12"
        style={{ background: "linear-gradient(120deg, var(--color-pink-soft), var(--color-lavender-soft) 60%, var(--color-teal-soft))" }}
      >
        <div className="mx-auto flex max-w-[1200px] flex-wrap items-center gap-7">
          <Avatar src={channel.avatar_url} name={channel.title} size={120} />
          <div className="flex min-w-[280px] flex-1 flex-col gap-2.5">
            <span className="text-sm text-muted">
              채널 › {topicLabels.join(" · ") || "주제 없음"}
            </span>
            <h1 className="font-serif text-4xl font-bold text-ink md:text-[44px]">{channel.title}</h1>
            <span className="text-sm text-muted">
              {channel.handle}
              {firstMonth ? ` · 첫 영상 ${firstMonth}` : ""}
            </span>
            <div className="flex flex-wrap gap-2">
              {channel.attributes.map((tag) => (
                <SelfTag key={`${tag.attr}-${tag.value}`} tag={tag} />
              ))}
            </div>
            {evidence ? <span className="text-xs text-muted">근거: {evidence}</span> : null}
          </div>
          <a
            href={channel.url}
            target="_blank"
            rel="noopener noreferrer"
            className="rounded-full border-[1.5px] border-ink bg-surface px-5 py-3 text-[15px] font-bold text-ink hover:bg-bg"
          >
            유튜브에서 보기
          </a>
        </div>
      </section>

      <div className="mx-auto flex max-w-[1200px] flex-col gap-10 px-6 py-8">
        <div className="flex flex-col gap-6 lg:flex-row">
          <div className="flex min-w-0 flex-1 flex-col gap-5">
            <section className="flex flex-col gap-2.5 rounded-2xl border border-line bg-surface p-5">
              <strong className="text-base text-ink">소개</strong>
              <p className="whitespace-pre-line text-sm leading-relaxed text-ink">{channel.description}</p>
            </section>
            <section className="flex flex-col gap-3 rounded-2xl border border-line bg-surface p-5">
              <strong className="text-base text-ink">최근 영상</strong>
              {channel.recent_videos.length === 0 ? (
                <span className="text-sm text-muted">최근 영상이 없습니다</span>
              ) : (
                <ul className="flex flex-col gap-2.5">
                  {channel.recent_videos.map((video) => (
                    <li key={video.video_id} className="flex flex-wrap items-baseline gap-x-2 text-sm">
                      <a
                        href={`https://www.youtube.com/watch?v=${video.video_id}`}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-ink hover:text-accent"
                      >
                        {video.title}
                      </a>
                      <span className="text-xs text-muted">{formatDate(video.published_at)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>

          <aside className="flex w-full flex-col gap-4 lg:w-[320px] lg:shrink-0">
            <div className="flex flex-col gap-2.5 rounded-2xl border border-line bg-surface p-5">
              <strong className="text-base text-ink">속한 편</strong>
              {channel.episodes.length === 0 ? (
                <span className="text-sm text-muted">아직 속한 편이 없습니다</span>
              ) : (
                channel.episodes.map((ep) => (
                  <Fragment key={ep.key}>
                    <Link href={`/episodes/${ep.key}/`} className="text-sm font-bold text-teal hover:text-ink">
                      {ep.title} →
                    </Link>
                    {ep.intro ? (
                      <>
                        <span className="text-xs text-muted">채널 레이더 소개 · AI로 쓰고 자료 범위 안에서 검사한 글</span>
                        <p className="text-sm leading-relaxed text-muted">{ep.intro}</p>
                      </>
                    ) : null}
                  </Fragment>
                ))
              )}
            </div>
          </aside>
        </div>

        <section className="flex flex-col gap-6 border-t border-line pt-8">
          <div className="flex flex-col gap-1.5">
            <h2 className="font-serif text-2xl font-bold text-ink">선정 기준 자료</h2>
            <p className="text-sm text-muted">
              TOP10 편을 고를 때 쓴 공개 수치입니다. YouTube 공식 지표가 아닌 자체 정리입니다.
            </p>
          </div>

          <div className="grid grid-cols-2 gap-3.5 lg:grid-cols-4">
            <StatCard
              label="구독자"
              value={channel.subscribers === null ? "비공개" : compactCount(channel.subscribers)}
              sub={channel.subscribers === null ? "유튜브 공개 설정" : `유튜브 공개 수치 · ${dateText}`}
            />
            <StatCard label="누적 조회수" value={compactCount(channel.total_views)} sub={`유튜브 공개 수치 · ${dateText}`} />
            <StatCard
              label="일반 / 쇼츠"
              value={`${formatNumber(channel.long_count)} / ${formatNumber(channel.short_count)}`}
              sub={longFocus ? "긴 영상 중심" : `유튜브 공개 수치 · ${dateText}`}
            />
            <StatCard label={fourth.label} value={fourth.value} sub={`유튜브 공개 수치 · ${dateText}`} />
          </div>

          {ranked ? null : (
            <p className="rounded-xl bg-lavender-soft px-4 py-2.5 text-sm text-muted">
              수락 뒤에만 보이는 칸: 최근 10편 총 조회수 · 속한 편 순위
            </p>
          )}

          <div className="flex flex-col gap-6 lg:flex-row">
            <div className="flex min-w-0 flex-1 flex-col gap-5">
              <section className="flex flex-col gap-3 rounded-2xl border border-line bg-surface p-5">
                <div className="flex flex-wrap justify-between gap-2">
                  <strong className="text-base text-ink">구독자 추이</strong>
                  <span className="text-xs text-muted">매일 스냅샷 · 최근 30일</span>
                </div>
                <SubscriberChart series={channel.series} />
              </section>
              <section className="flex flex-col gap-3 rounded-2xl border border-line bg-surface p-5">
                <div className="flex flex-wrap justify-between gap-2">
                  <strong className="text-base text-ink">최근 영상 {channel.recent_videos.length}편 조회수</strong>
                  <span className="flex flex-wrap gap-3 text-xs text-muted">
                    <span>
                      <span className="text-accent">■</span> 터진 영상
                    </span>
                    <span>
                      <span className="text-[#C9B6E2]">■</span> 쇼츠
                    </span>
                  </span>
                </div>
                <RecentVideosChart recent={channel.recent_videos} popular={channel.popular_videos} />
              </section>
            </div>

            <aside className="flex w-full flex-col gap-4 lg:w-[320px] lg:shrink-0">
              <div className="flex flex-col gap-3 rounded-2xl border border-line bg-surface p-5">
                <strong className="text-base text-ink">터진 영상</strong>
                {channel.popular_videos.map((video) => (
                  <a
                    key={video.video_id}
                    href={`https://www.youtube.com/watch?v=${video.video_id}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="flex items-center gap-2.5 hover:text-accent"
                  >
                    <div className="w-24 shrink-0">
                      {/* eslint-disable-next-line @next/next/no-img-element -- 정적 내보내기 + 외부 그림 */}
                      <img
                        src={thumbUrl(video.video_id)}
                        alt=""
                        loading="lazy"
                        width={96}
                        height={54}
                        className="aspect-video w-full rounded-lg bg-pink-soft object-cover"
                      />
                    </div>
                    <span className="flex min-w-0 flex-col text-[13px] leading-snug">
                      <span className="line-clamp-2 text-ink">{video.title}</span>
                      <span className="tnum text-muted">{compactCount(video.views)}회</span>
                    </span>
                  </a>
                ))}
              </div>
            </aside>
          </div>
        </section>
      </div>
    </>
  );
}
