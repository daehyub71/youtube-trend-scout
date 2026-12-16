import { describe, expect, it } from "vitest";

import { BAR_COLORS, seriesReadiness, subscriberPoints, videoBars } from "@/components/channel/chartData";
import type { SeriesPoint, VideoWithViews } from "@/lib/types";

const series: SeriesPoint[] = [
  { date: "2026-12-03", subscribers: 4300, total_views: 1 },
  { date: "2026-12-01", subscribers: 4200, total_views: 1 },
  { date: "2026-12-02", subscribers: null, total_views: 1 },
];

const video = (id: string, publishedAt: string, views: number, isShort = false): VideoWithViews => ({
  video_id: id,
  title: `영상 ${id}`,
  published_at: publishedAt,
  views,
  is_short: isShort,
});

describe("구독자 추이 자료", () => {
  it("날짜 오름차순으로 놓고 구독자 없는 날은 null 로 둔다", () => {
    const points = subscriberPoints(series);
    expect(points.labels).toEqual(["12-01", "12-02", "12-03"]);
    expect(points.values).toEqual([4200, null, 4300]);
  });

  it("원본 배열은 바꾸지 않는다", () => {
    const copy = [...series];
    subscriberPoints(series);
    expect(series).toEqual(copy);
  });

  it("구독자 숫자가 2일치 미만이면 그래프를 그리지 않는다", () => {
    expect(seriesReadiness([series[0]])).toEqual({ ready: false, n: 1 });
    expect(seriesReadiness(series)).toEqual({ ready: true, n: 2 });
    expect(seriesReadiness([])).toEqual({ ready: false, n: 0 });
  });
});

describe("최근 영상 막대", () => {
  const recent = [
    video("c", "2026-12-03T20:00:00+09:00", 500),
    video("a", "2026-12-01T20:00:00+09:00", 100, true),
    video("b", "2026-12-02T20:00:00+09:00", 300),
    video("d", "2026-12-04T20:00:00+09:00", 900),
  ];
  const popular = [video("d", "2026-12-04T20:00:00+09:00", 900), video("c", "2026-12-03T20:00:00+09:00", 500)];

  it("공개일 오름차순(오래된 것 → 새것)으로 놓는다", () => {
    expect(videoBars(recent, popular).map((b) => b.videoId)).toEqual(["a", "b", "c", "d"]);
  });

  it("막대 색: 인기 영상 자홍 · 쇼츠 라벤더 · 나머지 분홍", () => {
    const bars = videoBars(recent, popular);
    expect(bars.map((b) => b.color)).toEqual([
      BAR_COLORS.short, // a: 쇼츠
      BAR_COLORS.normal, // b: 일반
      BAR_COLORS.top, // c: 인기
      BAR_COLORS.top, // d: 인기
    ]);
    expect(BAR_COLORS.top).toBe("#B92D72");
    expect(BAR_COLORS.short).toBe("#C9B6E2");
    expect(BAR_COLORS.normal).toBe("#F2B3C2");
  });

  it("인기 영상은 앞 3편만 터진 영상으로 본다", () => {
    const four = [video("1", "2026-12-01T10:00:00+09:00", 1), video("2", "2026-12-02T10:00:00+09:00", 2)];
    const top = [
      video("1", "2026-12-01T10:00:00+09:00", 1),
      video("2", "2026-12-02T10:00:00+09:00", 2),
      video("3", "2026-12-03T10:00:00+09:00", 3),
      video("4", "2026-12-04T10:00:00+09:00", 4),
    ];
    const kinds = videoBars([...four, video("3", "2026-12-03T10:00:00+09:00", 3), video("4", "2026-12-04T10:00:00+09:00", 4)], top).map((b) => b.kind);
    expect(kinds).toEqual(["top", "top", "top", "normal"]);
  });

  it("막대 값과 날짜 표기를 그대로 담는다", () => {
    const [first] = videoBars(recent, popular);
    expect(first).toMatchObject({ videoId: "a", views: 100, date: "2026-12-01", kind: "short" });
  });
});
