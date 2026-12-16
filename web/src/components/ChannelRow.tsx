import Link from "next/link";

import { Avatar } from "@/components/Avatar";
import { SelfTag } from "@/components/SelfTag";
import { Thumb } from "@/components/Thumb";
import { compactCount } from "@/lib/format";
import type { ChannelSummary } from "@/lib/types";

/**
 * 채널 한 줄. 순위 · 최근 10편 총 조회수는 자료에 그 키가 있을 때만 그린다(수락 전에는 키가 없다).
 *
 * @param props.channel 채널 요약.
 * @param props.compact 휴대폰 · 좁은 칸용: 소개 · 미리보기 그림을 뺀다.
 */
export function ChannelRow({ channel, compact = false }: { channel: ChannelSummary; compact?: boolean }) {
  const hasRank = channel.rank !== undefined;
  const hasTotal = channel.total_views_recent !== undefined;
  const latest = channel.latest_video;

  return (
    <li className="flex items-center gap-4 border-b border-line py-4 last:border-b-0">
      {hasRank ? <span className="tnum w-10 shrink-0 text-right text-2xl font-extrabold text-accent">{channel.rank}</span> : null}
      <Avatar src={channel.avatar_url} name={channel.title} size={compact ? 40 : 52} />
      <div className="min-w-0 flex-1">
        <Link href={`/channels/${channel.channel_id}/`} className="font-bold text-ink hover:text-accent">
          {channel.title}
        </Link>
        {compact ? null : <p className="mt-0.5 line-clamp-1 text-sm text-muted">{channel.blurb}</p>}
        <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
          {channel.attributes.map((tag) => (
            <SelfTag key={`${tag.attr}-${tag.value}`} tag={tag} />
          ))}
          <span className="tnum text-xs text-muted">
            구독자 {channel.subscribers === null ? "비공개" : compactCount(channel.subscribers)}
          </span>
        </div>
      </div>
      {hasTotal ? (
        <div className="shrink-0 text-right">
          <p className="text-xs text-muted">최근 10편 총 조회수</p>
          <p className="tnum font-bold text-ink">{compactCount(channel.total_views_recent as number)}회</p>
        </div>
      ) : null}
      {!compact && latest ? (
        <div className="hidden w-40 shrink-0 md:block">
          <Thumb videoId={latest.video_id} title={latest.title} />
        </div>
      ) : null}
    </li>
  );
}
