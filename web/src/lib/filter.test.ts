import { describe, expect, it } from "vitest";

import type { ChannelSummary } from "./types";
import {
  applyConditions,
  availableChips,
  parseConditions,
  sortChannels,
  toQuery,
} from "./filter";

function makeChannel(over: Partial<ChannelSummary> & { channel_id: string }): ChannelSummary {
  return {
    title: "예시 채널 가",
    handle: "@fake",
    url: "https://www.youtube.com/channel/x",
    avatar_url: null,
    blurb: "",
    subscribers: 5000,
    total_views: 100000,
    long_count: 10,
    short_count: 0,
    first_video_at: "2025-06-01T00:00:00+09:00",
    last_upload_at: "2026-12-10T00:00:00+09:00",
    latest_video: null,
    attributes: [],
    ...over,
  };
}

const ASOF = "2026-12-15T06:30:00+09:00";

describe("parseConditions / toQuery", () => {
  it("URL 값을 조건으로 읽는다", () => {
    const c = parseConditions(new URLSearchParams("subs=1to10&gender=female&fresh=1"));
    expect(c).toEqual({ subs: "1to10", gender: "female", fresh: true });
  });

  it("모르는 값은 버린다", () => {
    const c = parseConditions({ subs: "huge", fresh: "0", gender: undefined });
    expect(c).toEqual({});
  });

  it("조건을 URL 쿼리 문자열로 쓰고 다시 읽으면 같다", () => {
    const original = { subs: "gte10" as const, fresh: true, longForm: true, gender: "female", rising: true };
    const query = toQuery(original);
    expect(query).toBe("subs=gte10&fresh=1&long=1&gender=female&rising=1");
    expect(parseConditions(new URLSearchParams(query))).toEqual(original);
  });

  it("조건이 없으면 빈 문자열", () => {
    expect(toQuery({})).toBe("");
  });
});

describe("applyConditions", () => {
  const channels = [
    makeChannel({ channel_id: "UCfakeChannel00000000001", subscribers: 9999 }),
    makeChannel({ channel_id: "UCfakeChannel00000000002", subscribers: 10000 }),
    makeChannel({ channel_id: "UCfakeChannel00000000003", subscribers: 99999 }),
    makeChannel({ channel_id: "UCfakeChannel00000000004", subscribers: 100000 }),
    makeChannel({ channel_id: "UCfakeChannel00000000005", subscribers: null }),
  ];

  it("구독자 lt1 은 1만 미만만", () => {
    const ids = applyConditions(channels, { subs: "lt1" }, ASOF, false).map((c) => c.channel_id);
    expect(ids).toEqual(["UCfakeChannel00000000001"]);
  });

  it("구독자 1to10 은 1만 이상 10만 미만", () => {
    const ids = applyConditions(channels, { subs: "1to10" }, ASOF, false).map((c) => c.channel_id);
    expect(ids).toEqual(["UCfakeChannel00000000002", "UCfakeChannel00000000003"]);
  });

  it("구독자 gte10 은 10만 이상, null 구독자는 어떤 구독자 조건도 통과 못 한다", () => {
    const ids = applyConditions(channels, { subs: "gte10" }, ASOF, false).map((c) => c.channel_id);
    expect(ids).toEqual(["UCfakeChannel00000000004"]);
    expect(applyConditions(channels, { subs: "lt1" }, ASOF, false)).not.toContain(channels[4]);
  });

  it("fresh 는 첫 영상이 기준일 365일 안이어야 한다", () => {
    const fresh = makeChannel({ channel_id: "UCfakeChannel00000000010", first_video_at: "2026-03-01T00:00:00+09:00" });
    const old = makeChannel({ channel_id: "UCfakeChannel00000000011", first_video_at: "2025-11-01T00:00:00+09:00" });
    const none = makeChannel({ channel_id: "UCfakeChannel00000000012", first_video_at: null });
    const out = applyConditions([fresh, old, none], { fresh: true }, ASOF, false);
    expect(out.map((c) => c.channel_id)).toEqual(["UCfakeChannel00000000010"]);
  });

  it("longForm 은 일반 영상이 70% 이상일 때만", () => {
    const long = makeChannel({ channel_id: "UCfakeChannel00000000020", long_count: 7, short_count: 3 });
    const shorty = makeChannel({ channel_id: "UCfakeChannel00000000021", long_count: 6, short_count: 4 });
    const empty = makeChannel({ channel_id: "UCfakeChannel00000000022", long_count: 0, short_count: 0 });
    const out = applyConditions([long, shorty, empty], { longForm: true }, ASOF, false);
    expect(out.map((c) => c.channel_id)).toEqual(["UCfakeChannel00000000020"]);
  });

  it("gender · age · group 은 attributes 의 attr/value 로만 맞춘다", () => {
    const tagged = makeChannel({
      channel_id: "UCfakeChannel00000000030",
      attributes: [
        { attr: "gender", value: "female", label: "여성", evidence: "e" },
        { attr: "age", value: "30s", label: "30대", evidence: "e" },
      ],
    });
    const plain = makeChannel({
      channel_id: "UCfakeChannel00000000031",
      title: "여성 이야기",
      blurb: "여성",
    });
    const byGender = applyConditions([tagged, plain], { gender: "female" }, ASOF, false);
    expect(byGender.map((c) => c.channel_id)).toEqual(["UCfakeChannel00000000030"]);
    expect(applyConditions([tagged, plain], { age: "40s" }, ASOF, false)).toEqual([]);
    expect(applyConditions([tagged, plain], { group: "solo" }, ASOF, false)).toEqual([]);
  });

  it("rising 은 수락 전에는 무시한다", () => {
    const out = applyConditions(channels, { rising: true }, ASOF, false);
    expect(out).toHaveLength(channels.length);
  });

  it("rising 은 수락 뒤에도 이 단계에서는 입력을 그대로 돌려준다", () => {
    const out = applyConditions(channels, { rising: true }, ASOF, true);
    expect(out).toEqual(channels);
  });
});

describe("sortChannels", () => {
  const a = makeChannel({ channel_id: "UCfakeChannel00000000040", title: "예시 채널 나", rank: 2 });
  const b = makeChannel({ channel_id: "UCfakeChannel00000000041", title: "예시 채널 가" });
  const c = makeChannel({ channel_id: "UCfakeChannel00000000042", title: "예시 채널 다", rank: 1 });

  it("수락 전에는 제목 가나다순", () => {
    const out = sortChannels([a, c, b], false).map((x) => x.title);
    expect(out).toEqual(["예시 채널 가", "예시 채널 나", "예시 채널 다"]);
  });

  it("수락 뒤에는 순위 오름차순, 순위 없는 채널은 맨 뒤", () => {
    const out = sortChannels([b, a, c], true).map((x) => x.channel_id);
    expect(out).toEqual([c.channel_id, a.channel_id, b.channel_id]);
  });

  it("원래 배열을 바꾸지 않는다", () => {
    const input = [a, b, c];
    sortChannels(input, true);
    expect(input).toEqual([a, b, c]);
  });
});

describe("availableChips", () => {
  const channels = [
    makeChannel({
      channel_id: "UCfakeChannel00000000050",
      subscribers: 5000,
      attributes: [{ attr: "gender", value: "female", label: "여성", evidence: "e" }],
    }),
    makeChannel({ channel_id: "UCfakeChannel00000000051", subscribers: 200000 }),
  ];

  it("구독자 버킷은 데이터에 있는 것만", () => {
    expect(availableChips(channels, false).subs).toEqual(["lt1", "gte10"]);
  });

  it("속성 값은 데이터에 있는 것만 라벨과 함께", () => {
    expect(availableChips(channels, false).gender).toEqual([{ value: "female", label: "여성" }]);
    expect(availableChips(channels, false).age).toEqual([]);
  });

  it("rising 칩은 수락 전에 숨긴다", () => {
    expect(availableChips(channels, false).rising).toBe(false);
    expect(availableChips(channels, true).rising).toBe(true);
  });
});
