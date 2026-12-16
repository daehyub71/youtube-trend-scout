import Link from "next/link";

import { compactCount, formatDate } from "@/lib/format";
import type { ChannelSummary } from "@/lib/types";

/**
 * 수락 전 「채널별 최근 영상 목록」 펼침: 제목 · 공개일. 순위는 싣지 않는다.
 *
 * @param props.channels 가나다순 채널 목록.
 */
export function RecentVideoDetails({ channels }: { channels: ChannelSummary[] }) {
  return (
    <details className="rounded-2xl border border-line bg-surface p-5">
      <summary className="cursor-pointer font-bold text-ink">채널별 최근 영상 목록 펼치기 — 제목 · 공개일</summary>
      <ul className="mt-4 flex flex-col gap-2 text-sm">
        {channels.map((channel) => (
          <li key={channel.channel_id} className="flex flex-wrap gap-x-3 border-b border-line py-2 last:border-b-0">
            <span className="font-bold text-ink">{channel.title}</span>
            {channel.latest_video ? (
              <>
                <span className="min-w-0 flex-1 text-muted">{channel.latest_video.title}</span>
                <span className="tnum text-muted">{formatDate(channel.latest_video.published_at)}</span>
              </>
            ) : (
              <span className="text-muted">영상 정보 없음</span>
            )}
          </li>
        ))}
      </ul>
    </details>
  );
}

/**
 * 수락 뒤 「집계 표」 펼침: 순위 · 채널 · 최근 10편 총 조회수 · 구독자.
 *
 * @param props.channels 순위순 채널 목록.
 */
export function RankTableDetails({ channels }: { channels: ChannelSummary[] }) {
  return (
    <details className="rounded-2xl border border-line bg-surface p-5">
      <summary className="cursor-pointer font-bold text-ink">집계 표 펼치기 — 최근 10편 총 조회수 · 구독자</summary>
      <div className="mt-4 overflow-x-auto">
        <table className="w-full min-w-[420px] text-left text-sm">
          <caption className="sr-only">TOP10 집계 표</caption>
          <thead>
            <tr className="border-b border-line text-muted">
              <th scope="col" className="py-2 font-bold">순위</th>
              <th scope="col" className="py-2 font-bold">채널</th>
              <th scope="col" className="py-2 text-right font-bold">최근 10편 총 조회수</th>
              <th scope="col" className="py-2 text-right font-bold">구독자</th>
            </tr>
          </thead>
          <tbody>
            {channels.map((channel) => (
              <tr key={channel.channel_id} className="border-b border-line last:border-b-0">
                <td className="tnum py-2 font-bold text-accent">{channel.rank}</td>
                <td className="py-2">
                  <Link href={`/channels/${channel.channel_id}/`} className="font-bold text-ink hover:text-accent">
                    {channel.title}
                  </Link>
                </td>
                <td className="tnum py-2 text-right">{compactCount(channel.total_views_recent ?? 0)}회</td>
                <td className="tnum py-2 text-right">
                  {channel.subscribers === null ? "비공개" : compactCount(channel.subscribers)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
