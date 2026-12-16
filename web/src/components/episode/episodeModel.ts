// 편 페이지 화면 도우미(순수 함수). 수락 전 · 수락 뒤 판정과 목록 정리를 한곳에 둔다.
import { RANKING_ONLY_KEYS, type ChannelSummary, type EpisodeFile, type SiteIndex } from "@/lib/types";

/** 편 페이지 표시 모드: before = 수락 전(순위 없음), ranked = 수락 뒤(순위 있음). */
export type EpisodeMode = "before" | "ranked";

/**
 * 표시 모드를 정한다. 공개 스위치(site.ranking_public)와 순위 키가 모두 있을 때만 ranked.
 * 웹에서 순위를 계산하지 않는다.
 *
 * @param site 사이트 색인.
 * @param channels 편의 본편 채널 목록.
 * @returns 표시 모드.
 */
export function episodeMode(site: Pick<SiteIndex, "ranking_public">, channels: ChannelSummary[]): EpisodeMode {
  const hasRankKeys = channels.some((c) => c.rank !== undefined);
  return site.ranking_public && hasRankKeys ? "ranked" : "before";
}

/**
 * 수락 전 모드에서 순위 관련 키를 떼어 낸 복사본을 만든다(자료에 실수로 들어 있어도 그리지 않는다).
 *
 * @param channel 채널 요약.
 * @returns 순위 키가 없는 채널 요약.
 */
export function stripRanking(channel: ChannelSummary): ChannelSummary {
  const copy: Record<string, unknown> = { ...channel };
  for (const key of RANKING_ONLY_KEYS) delete copy[key];
  return copy as unknown as ChannelSummary;
}

/**
 * 채널을 이름의 가나다순으로 정렬한 새 배열을 돌려준다.
 *
 * @param channels 채널 목록(원본은 바꾸지 않는다).
 * @returns 가나다순 목록.
 */
export function sortByName(channels: ChannelSummary[]): ChannelSummary[] {
  return [...channels].sort((a, b) => a.title.localeCompare(b.title, "ko"));
}

/** 접전 짝 한 쌍: 순위가 앞선 채널이 먼저 온다. */
export interface ClosePair {
  upper: ChannelSummary;
  lower: ChannelSummary;
}

/**
 * 접전 짝(close_call_with)을 중복 없이 모은다. 순위 순서대로 정렬한다.
 *
 * @param channels 순위가 붙은 채널 목록.
 * @returns 접전 짝 목록.
 */
export function closeCallPairs(channels: ChannelSummary[]): ClosePair[] {
  const byId = new Map(channels.map((c) => [c.channel_id, c]));
  const seen = new Set<string>();
  const pairs: ClosePair[] = [];
  for (const channel of channels) {
    for (const otherId of channel.close_call_with ?? []) {
      const other = byId.get(otherId);
      if (!other) continue;
      const key = [channel.channel_id, otherId].sort().join("|");
      if (seen.has(key)) continue;
      seen.add(key);
      const [upper, lower] = (channel.rank ?? 0) <= (other.rank ?? 0) ? [channel, other] : [other, channel];
      pairs.push({ upper, lower });
    }
  }
  return pairs.sort((a, b) => (a.upper.rank ?? 0) - (b.upper.rank ?? 0));
}

/**
 * 기준 시각 「2026-12-15…」에서 「2026년 12월」을 뽑는다(편 머리 표식).
 *
 * @param dateText YYYY-MM-DD 로 시작하는 문자열.
 * @returns 「2026년 12월」.
 */
export function yearMonthLabel(dateText: string): string {
  const [year, month] = dateText.slice(0, 7).split("-");
  return `${year}년 ${Number(month)}월`;
}

/**
 * 편 자료에서 주제 이름을 찾는다(없으면 주제 키를 그대로 쓴다).
 *
 * @param site 사이트 색인.
 * @param episode 편 자료.
 * @returns 주제 이름.
 */
export function topicLabelOf(site: Pick<SiteIndex, "topics">, episode: Pick<EpisodeFile, "topic">): string {
  return site.topics.find((t) => t.key === episode.topic)?.label ?? episode.topic;
}
