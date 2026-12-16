// 테스트 전용: 가짜 주제·편 자료에 수락 뒤 칸(rank · avg_views_recent · n_used · close_call_with)을 붙인 복사본.
// 실제 순위 계산이 아니다 — 화면이 순위 칸을 그리는지 확인하는 데만 쓴다.
import type { ChannelSummary, EpisodeFile, TopicFile } from "./types";

const CLOSE_CALL_RATIO = 0.05; // 평균이 5% 이내면 접전으로 표시

/** 채널 목록에 순위 칸을 붙인다(평균 조회수 내림차순). */
function rankChannels(channels: ChannelSummary[]): ChannelSummary[] {
  const withAvg = channels.map((channel) => {
    const uploads = Math.max(1, channel.long_count + channel.short_count);
    return { channel, avg: Math.round(channel.total_views / uploads) };
  });
  withAvg.sort((a, b) => b.avg - a.avg);
  return withAvg.map(({ channel, avg }, index) => {
    const next = withAvg[index + 1];
    const close =
      next !== undefined && Math.abs(next.avg - avg) <= avg * CLOSE_CALL_RATIO ? [next.channel.channel_id] : [];
    return {
      ...channel,
      rank: index + 1,
      avg_views_recent: avg,
      n_used: 10,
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
