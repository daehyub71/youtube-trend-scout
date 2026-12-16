// 채널 상세 그래프 자료 변환(순수 함수). Chart.js 를 부르지 않으므로 테스트가 쉽다.
import { formatDate, formatNumber } from "@/lib/format";
import type { SeriesPoint, VideoWithViews } from "@/lib/types";

/** 막대 색(DESIGN §4): 터진 영상 진달래 · 쇼츠 라벤더 · 나머지 새벽 분홍. */
export const BAR_COLORS = {
  top: "#B92D72",
  short: "#C9B6E2",
  normal: "#F2B3C2",
} as const;

/** 구독자 선 색(안개 청록). */
export const LINE_COLOR = "#2E6B77";

/** 막대 한 개. kind 는 색과 표의 구분 글자를 정한다. */
export interface VideoBar {
  videoId: string;
  title: string;
  publishedAt: string;
  date: string;
  views: number;
  kind: "top" | "short" | "normal";
  color: string;
}

/** 구독자 선 자료: 날짜 오름차순, 구독자 없는 날은 null(선이 끊긴다). */
export interface SubscriberPoints {
  labels: string[];
  values: (number | null)[];
}

/** 구독자 추이 그래프를 그릴지 정한다: 구독자 숫자가 2일치 이상이어야 한다. */
export interface SeriesReadiness {
  ready: boolean;
  n: number;
}

/**
 * 구독자 추이를 날짜 오름차순으로 바꾼다.
 *
 * @param series 채널 자료의 30일 추이(원본은 바꾸지 않는다).
 * @returns 라벨(MM-DD)과 값 배열.
 */
export function subscriberPoints(series: SeriesPoint[]): SubscriberPoints {
  const sorted = [...series].sort((a, b) => a.date.localeCompare(b.date));
  return {
    labels: sorted.map((p) => p.date.slice(5)),
    values: sorted.map((p) => p.subscribers),
  };
}

/**
 * 추이 그래프를 그릴 만큼 쌓였는지 본다.
 *
 * @param series 채널 자료의 30일 추이.
 * @returns ready 와 구독자 숫자가 있는 날 수(n).
 */
export function seriesReadiness(series: SeriesPoint[]): SeriesReadiness {
  const n = series.filter((p) => p.subscribers !== null).length;
  return { ready: n >= 2, n };
}

/**
 * 최근 영상을 공개일 오름차순(오래된 것 → 새것)으로 놓고 막대 색을 정한다.
 * 색 순서: 인기 영상(popular 앞 3편) 자홍 → 쇼츠 라벤더 → 나머지 분홍.
 *
 * @param recent 최근 영상 목록(원본은 바꾸지 않는다).
 * @param popular 인기 영상 목록(앞 3편이 터진 영상).
 * @returns 막대 목록.
 */
export function videoBars(recent: VideoWithViews[], popular: VideoWithViews[]): VideoBar[] {
  const topIds = new Set(popular.slice(0, 3).map((v) => v.video_id));
  return [...recent]
    .sort((a, b) => a.published_at.localeCompare(b.published_at))
    .map((v) => {
      const kind: VideoBar["kind"] = topIds.has(v.video_id) ? "top" : v.is_short ? "short" : "normal";
      return {
        videoId: v.video_id,
        title: v.title,
        publishedAt: v.published_at,
        date: formatDate(v.published_at),
        views: v.views,
        kind,
        color: BAR_COLORS[kind],
      };
    });
}

/** 막대 종류의 표 이름. */
export const KIND_LABEL: Record<VideoBar["kind"], string> = {
  top: "터진 영상",
  short: "쇼츠",
  normal: "일반",
};

/**
 * 축 눈금 · 표의 수 표기(쉼표).
 *
 * @param value 수.
 * @returns 쉼표 표기 문자열.
 */
export function axisNumber(value: number): string {
  return formatNumber(value);
}
