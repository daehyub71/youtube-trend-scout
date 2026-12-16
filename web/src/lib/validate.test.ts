import { describe, expect, it } from "vitest";

import { findBadValues } from "./validate";

// 가짜 값만 쓴다(실데이터 값 금지).
const FAKE_CID = "UC" + "fake".padEnd(22, "0"); // UC + 22자
const FAKE_VID = "fakeVid0001"; // 11자
const FAKE_AVATAR = "https://yt3.ggpht.com/fakeAvatar=s88";

describe("findBadValues", () => {
  it("허용 목록에 맞는 값은 문제가 없다", () => {
    const node = {
      channel_id: FAKE_CID,
      video_id: FAKE_VID,
      url: `https://www.youtube.com/channel/${FAKE_CID}`,
      avatar_url: FAKE_AVATAR,
      bg: "/topic-bg/home-workout.jpg",
      blurb: "아무 글이나 와도 된다",
    };
    expect(findBadValues(node, "site.json")).toEqual([]);
  });

  it("avatar_url 은 null 을 허용한다", () => {
    expect(findBadValues({ avatar_url: null }, "channels/a.json")).toEqual([]);
  });

  it("javascript: 주소는 문제 한 건", () => {
    const problems = findBadValues({ url: "javascript:alert(1)" }, "channels/a.json");
    expect(problems).toHaveLength(1);
    expect(problems[0]).toBe("channels/a.json: url 형식 오류");
  });

  it("http:// 주소는 문제 한 건", () => {
    const problems = findBadValues({ url: `http://www.youtube.com/channel/${FAKE_CID}` }, "p");
    expect(problems).toHaveLength(1);
  });

  it("허용되지 않은 도메인의 avatar_url 은 문제 한 건", () => {
    const problems = findBadValues({ avatar_url: "https://evil.example.com/a.png" }, "p");
    expect(problems).toHaveLength(1);
    expect(problems[0]).toBe("p: avatar_url 형식 오류");
  });

  it("10자 video_id 는 문제 한 건", () => {
    const problems = findBadValues({ video_id: "fakeVid001" }, "p");
    expect(problems).toHaveLength(1);
  });

  it("잘못된 channel_id 는 문제 한 건", () => {
    const problems = findBadValues({ channel_id: "UCshort" }, "p");
    expect(problems).toHaveLength(1);
    expect(problems[0]).toBe("p: channel_id 형식 오류");
  });

  it("잘못된 bg 는 문제 한 건", () => {
    const problems = findBadValues({ bg: "/topic-bg/../etc.jpg" }, "p");
    expect(problems).toHaveLength(1);
  });

  it("배열 안의 객체를 끝까지 검사한다", () => {
    const node = {
      channels: [{ channel_id: FAKE_CID }, { channel_id: "bad" }],
      nested: [[{ video_id: "x" }]],
    };
    const problems = findBadValues(node, "channels/a.json");
    expect(problems).toEqual([
      "channels/a.json.channels[1]: channel_id 형식 오류",
      "channels/a.json.nested[0][0]: video_id 형식 오류",
    ]);
  });

  it("문제 문자열에는 값이 들어가지 않는다", () => {
    const bad = "javascript:alert(secret)";
    const [problem] = findBadValues({ url: bad }, "p");
    expect(problem).not.toContain("secret");
  });
});
