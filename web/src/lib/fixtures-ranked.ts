// 테스트 전용: 가짜 주제·편 자료에 수락 뒤 칸(rank · avg_views_recent · total_views_recent · n_used · close_call_with)을 붙인 복사본.
// 실제 순위 계산이 아니다 — 화면이 순위 칸을 그리는지 확인하는 데만 쓴다.
import type { ChannelSummary, EpisodeFile, TopicFile } from "./types";

const CLOSE_CALL_RATIO = 0.05; // 총 조회수가 5% 이내면 접전으로 표시
const N_USED = 10; // 최근 일반 영상 편수

/** 채널 목록에 순위 칸을 붙인다(최근 10편 총 조회수 내림차순, 총 조회수 = 평균 × 10편). */
function rankChannels(channels: ChannelSummary[]): ChannelSummary[] {
  const withTotal = channels.map((channel) => {
    const uploads = Math.max(1, channel.long_count + channel.short_count);
    const avg = Math.round(channel.total_views / uploads);
    return { channel, avg, total: avg * N_USED };
  });
  withTotal.sort((a, b) => b.total - a.total);
  return withTotal.map(({ channel, avg, total }, index) => {
    const next = withTotal[index + 1];
    const close =
      next !== undefined && Math.abs(next.total - total) <= total * CLOSE_CALL_RATIO ? [next.channel.channel_id] : [];
    return {
      ...channel,
      rank: index + 1,
      avg_views_recent: avg,
      total_views_recent: total,
      n_used: N_USED,
      close_call_with: close,
    };
  });
}

/** 편 자료의 수락 뒤 복사본. 원본은 바꾸지 않는다. */
export function rankedEpisode(episode: EpisodeFile): EpisodeFile {
  return { ...episode, channels: rankChannels(episode.channels) };
}

/** 주제 자료의 수락 뒤 복사본. 원본은 바꾸지 않는다. */
export function rankedTopic(topic: TopicFile): TopicFile {
  return { ...topic, channels: rankChannels(topic.channels) };
}
