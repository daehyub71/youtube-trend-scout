import path from "node:path";

import { describe, expect, it } from "vitest";

import { getChannel, getEpisode, getSite, getTopic, listChannelIds, listEpisodeKeys, listTopicKeys } from "./data";

// 테스트는 web/ 에서 실행한다(npm test). 자료는 가짜 fixtures 를 직접 가리킨다.
const FIXTURES = path.resolve(process.cwd(), "fixtures");

describe("데이터 로더 (fixtures)", () => {
  it("사이트 색인: 수락 전 모드, 주제 27개, 편 1개", () => {
    const site = getSite(FIXTURES);
    expect(site.schema).toBe("site/1");
    expect(site.ranking_public).toBe(false);
    expect(site.topics).toHaveLength(27);
    expect(site.episodes.map((e) => e.key)).toEqual(["hiking-longform"]);
  });

  it("주제 파일: 등산 채널 12곳", () => {
    const topic = getTopic("hiking", FIXTURES);
    expect(topic.label).toBe("등산");
    expect(topic.channels).toHaveLength(12);
  });

  it("편 파일: TOP10 본편 10곳과 예비 2곳", () => {
    const episode = getEpisode("hiking-longform", FIXTURES);
    expect(episode.channels).toHaveLength(10);
    expect(episode.reserve).toHaveLength(2);
  });

  it("채널 파일: 추이 30일 · 최근 20편 · 인기 3편", () => {
    const [firstId] = listChannelIds(FIXTURES);
    const channel = getChannel(firstId, FIXTURES);
    expect(channel.series).toHaveLength(30);
    expect(channel.recent_videos).toHaveLength(20);
    expect(channel.popular_videos).toHaveLength(3);
  });

  it("목록 함수: 활성 주제 · 편 · 채널 id", () => {
    expect(listTopicKeys(FIXTURES)).toEqual(["hiking"]);
    expect(listEpisodeKeys(FIXTURES)).toEqual(["hiking-longform"]);
    expect(listChannelIds(FIXTURES)).toHaveLength(12);
  });

  it("site.json 이 없으면 고치는 방법을 알려 주며 던진다", () => {
    const missing = path.resolve(process.cwd(), "no-such-data-dir");
    expect(() => getSite(missing)).toThrow(/prepare-data/);
  });
});
