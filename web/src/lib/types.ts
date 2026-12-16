// 사이트 공개 자료 계약 `site/1` — 파이썬 pipeline/site_schema.py 와 같은 모양(PLAN §4-1).
// 수락 전 모드(rankingPublic=false)에서는 「수락 뒤에만」 표시가 붙은 키가 자료에 없다.
// 화면은 키가 없으면 그 칸을 그리지 않는다.

export const SITE_SCHEMA = "site/1";

/** 수락 전에는 어디에도 나오면 안 되는 키(파이썬 RANKING_ONLY_KEYS 와 같다). */
export const RANKING_ONLY_KEYS = [
  "rank",
  "avg_views_recent",
  "total_views_recent",
  "n_used",
  "close_call_with",
  "efficiency",
  "score",
  "growth",
  "delta",
  "upload_interval_days",
] as const;

export interface FieldEntry {
  key: string;
  label: string;
}

export interface TopicEntry {
  key: string;
  label: string;
  field: string;
  bg: string; // "/topic-bg/<key>.jpg"
  status: "active" | "planned";
  channel_count: number;
  asof: string | null;
}

export interface EpisodeEntry {
  key: string;
  title: string;
  topic: string;
  asof: string;
  channel_count: number;
}

export interface SiteIndex {
  schema: string;
  generated_at: string;
  asof: string;
  ranking_public: boolean;
  fields: FieldEntry[];
  topics: TopicEntry[];
  episodes: EpisodeEntry[];
}

export interface PublicTag {
  attr: string; // gender · age · group (config/attributes.json 키)
  value: string;
  label: string;
  evidence: string;
}

/** 미리보기 그림: https://i.ytimg.com/vi/<video_id>/mqdefault.jpg */
export interface VideoLite {
  video_id: string;
  title: string;
  published_at: string;
}

export interface VideoWithViews extends VideoLite {
  views: number;
  is_short: boolean;
}

export interface ChannelSummary {
  channel_id: string;
  title: string;
  handle: string;
  url: string;
  avatar_url: string | null;
  blurb: string;
  subscribers: number | null;
  total_views: number;
  long_count: number;
  short_count: number;
  first_video_at: string | null;
  last_upload_at: string | null;
  latest_video: VideoLite | null;
  attributes: PublicTag[];
  // ── 수락 뒤에만 ──
  rank?: number;
  avg_views_recent?: number;
  total_views_recent?: number;
  n_used?: number;
  close_call_with?: string[];
  upload_interval_days?: number;
}

export interface TopicFile {
  schema: string;
  key: string;
  label: string;
  field: string;
  bg: string;
  asof: string;
  channels: ChannelSummary[];
}

export interface EpisodeCriteria {
  metric: string;
  exclude: string;
  target: string;
}

export interface EpisodeFile {
  schema: string;
  key: string;
  title: string;
  topic: string;
  asof: string;
  criteria: EpisodeCriteria;
  channels: ChannelSummary[];
  reserve: ChannelSummary[];
}

export interface SeriesPoint {
  date: string; // YYYY-MM-DD
  subscribers: number | null;
  total_views: number;
}

export interface EpisodeRef {
  key: string;
  title: string;
  /** 검사 게이트를 통과한 대본 카드의 소개 글(없으면 키 없음). */
  intro?: string;
}

export interface ChannelFile extends ChannelSummary {
  schema: string;
  description: string;
  topics: string[];
  episodes: EpisodeRef[];
  series: SeriesPoint[];
  recent_videos: VideoWithViews[];
  popular_videos: VideoWithViews[];
}
