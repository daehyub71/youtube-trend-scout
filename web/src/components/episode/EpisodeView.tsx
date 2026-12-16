import { Badge } from "@/components/Badge";
import { BeforeNotice } from "@/components/BeforeNotice";
import { ChannelRow } from "@/components/ChannelRow";
import { Hero } from "@/components/Hero";
import { SectionHeader } from "@/components/SectionHeader";
import { CloseCallStrip } from "@/components/episode/CloseCallStrip";
import { CopyLinkButton } from "@/components/episode/CopyLinkButton";
import { CriteriaCards } from "@/components/episode/CriteriaCards";
import { RecentVideoDetails, RankTableDetails } from "@/components/episode/EpisodeDetails";
import { ReserveToggle } from "@/components/episode/ReserveToggle";
import {
  closeCallPairs,
  episodeMode,
  sortByName,
  stripRanking,
  topicLabelOf,
  yearMonthLabel,
} from "@/components/episode/episodeModel";
import { formatAsof, formatDate } from "@/lib/format";
import type { EpisodeFile, SiteIndex } from "@/lib/types";

/**
 * TOP10 편 화면. 수락 전 · 수락 뒤 모드는 episodeMode 가 정한다.
 *
 * @param props.site 사이트 색인.
 * @param props.episode 편 자료.
 */
export function EpisodeView({ site, episode }: { site: SiteIndex; episode: EpisodeFile }) {
  const mode = episodeMode(site, episode.channels);
  const ranked = mode === "ranked";
  const topic = site.topics.find((t) => t.key === episode.topic);
  const topicLabel = topicLabelOf(site, episode);
  const asofText = formatAsof(episode.asof);

  // 수락 전에는 순위 관련 키를 떼고, 가나다순으로 그린다.
  const beforeChannels = sortByName(episode.channels.map(stripRanking));
  const beforeReserve = sortByName(episode.reserve.map(stripRanking));
  const rankedChannels = [...episode.channels].sort((a, b) => (a.rank ?? 0) - (b.rank ?? 0));

  return (
    <>
      <Hero bg={topic?.bg ?? `/topic-bg/${episode.topic}.jpg`} size="lg">
        <span className="self-start">
          {ranked ? (
            <Badge variant="asof">자체 집계 · {asofText}</Badge>
          ) : (
            <Badge variant="pending">순위 공개 준비 중</Badge>
          )}
        </span>
        <span className="text-sm font-bold text-accent">
          TOP10 편 · {topicLabel} · {yearMonthLabel(formatDate(episode.asof))}
        </span>
        <h1 className="max-w-[640px] font-serif text-4xl font-bold leading-snug text-ink md:text-5xl">{episode.title}</h1>
        <div className="mt-2 flex flex-wrap gap-3">
          <span
            aria-disabled="true"
            className="cursor-not-allowed rounded-full bg-accent/40 px-6 py-3 text-[15px] font-bold text-white"
          >
            영상 보러 가기 (공개 뒤)
          </span>
          <CopyLinkButton />
        </div>
      </Hero>

      <div className="mx-auto flex max-w-[1200px] flex-col gap-6 px-6 py-8">
        {ranked ? (
          <>
            <CriteriaCards criteria={episode.criteria} asofText={asofText} />
            <CloseCallStrip pairs={closeCallPairs(episode.channels)} />
            <SectionHeader id="top10" title="TOP10" />
            <ul className="rounded-2xl border border-line bg-surface px-5">
              {rankedChannels.map((channel) => (
                <ChannelRow key={channel.channel_id} channel={channel} />
              ))}
            </ul>
            <RankTableDetails channels={rankedChannels} />
          </>
        ) : (
          <>
            <BeforeNotice />
            <SectionHeader id="channels" title="이 편의 채널 (가나다순)" />
            <ul className="rounded-2xl border border-line bg-surface px-5">
              {beforeChannels.map((channel) => (
                <ChannelRow key={channel.channel_id} channel={channel} />
              ))}
            </ul>
            {episode.reserve.length > 0 ? (
              <ReserveToggle>
                <ul className="rounded-2xl border border-line bg-surface px-5">
                  {beforeReserve.map((channel) => (
                    <ChannelRow key={channel.channel_id} channel={channel} />
                  ))}
                </ul>
              </ReserveToggle>
            ) : null}
            <RecentVideoDetails channels={beforeChannels} />
          </>
        )}

        <p className="text-sm text-muted">
          이 편에서 빼 달라는 요청은 제외 요청으로 받습니다. 요청 방법은{" "}
          <a href="/about/#request" className="font-bold text-teal underline underline-offset-4">
            안내 페이지
          </a>
          에 있습니다.
        </p>
      </div>
    </>
  );
}
