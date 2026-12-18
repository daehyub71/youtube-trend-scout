import { describe, expect, it } from "vitest";

import { findForbidden, isChannelReference, validateDraft, validateRequest } from "./requestRules";

const TOKEN = "tok-example";

describe("requestRules 금지 내용", () => {
  it("request_rules_rejects_phone_numbers", () => {
    expect(findForbidden("연락처 010-1234-5678")).toBe("phone");
    expect(findForbidden("대표번호 1588-1234 문의")).toBe("phone");
    expect(findForbidden("공일공 일이삼사 오육칠팔")).toBe("phone");
    expect(findForbidden("01012345678")).toBe("phone");
  });

  it("request_rules_allows_dates_and_postal_codes", () => {
    expect(findForbidden("2026.12.10 방송 주제")).toBeNull();
    expect(findForbidden("서울 (04524) 근처 등산")).toBeNull();
  });

  it("request_rules_rejects_links_emails_and_contacts", () => {
    expect(findForbidden("https://example.com 참고")).toBe("link");
    expect(findForbidden("example.com 보세요")).toBe("link");
    expect(findForbidden("mail user@example")).toBe("email");
    expect(findForbidden("카톡: abc123")).toBe("contact");
    expect(findForbidden("텔레그램 아이디 abc_12")).toBe("contact");
    expect(findForbidden("인스타 id: my_shop")).toBe("contact");
    expect(findForbidden("오픈채팅으로 연락 주세요")).toBe("contact");
  });

  it("request_rules_allows_messenger_words_as_topics", () => {
    expect(findForbidden("인스타 릴스 잘 만드는 유튜버")).toBeNull();
    expect(findForbidden("텔레그램 봇 만들기")).toBeNull();
    expect(findForbidden("카톡 이모티콘 작가")).toBeNull();
  });

  it("request_rules_rejects_zero_width_and_bidi_characters", () => {
    expect(findForbidden("등산​유튜버")).toBe("invisible");
    expect(findForbidden("등산‮유튜버")).toBe("invisible");
    expect(findForbidden("등산\u0007유튜버")).toBe("control");
  });

  it("request_rules_rejects_angle_brackets", () => {
    expect(findForbidden("<b>등산</b>")).toBe("html");
  });
});

describe("validateDraft 주제 요청", () => {
  it("request_topic_accepts_minimal_input", () => {
    const r = validateDraft({ kind: "topic", topic: "  긴 영상 등산  ", conditions: "", message: "" });
    expect(r).toEqual({
      ok: true,
      value: { kind: "topic", topic: "긴 영상 등산", conditions: "", message: "" },
    });
  });

  it("request_topic_requires_topic", () => {
    const r = validateDraft({ kind: "topic", topic: "   ", conditions: "", message: "" });
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.field).toBe("topic");
  });

  it("request_topic_limits_length_in_code_points", () => {
    expect(validateDraft({ kind: "topic", topic: "가".repeat(100), conditions: "", message: "" }).ok).toBe(true);
    const over = validateDraft({ kind: "topic", topic: "가".repeat(101), conditions: "", message: "" });
    expect(over.ok).toBe(false);
  });

  it("request_topic_reports_forbidden_content", () => {
    const r = validateDraft({ kind: "topic", topic: "010-1234-5678", conditions: "", message: "" });
    expect(r.ok).toBe(false);
    if (!r.ok) {
      expect(r.error).toBe("forbidden_content");
      expect(r.field).toBe("topic");
      expect(r.message).toContain("전화번호");
    }
  });
});

describe("validateDraft 제외 요청 채널 주소", () => {
  const good = [
    "https://www.youtube.com/@example",
    "https://youtube.com/@example",
    "https://m.youtube.com/@example",
    "https://www.youtube.com/channel/UCxxxxxxxxxxxxxxxxxxxxxx",
    "https://www.youtube.com/c/example-name",
    "@example",
    "@예시채널",
  ];
  for (const channel of good) {
    it(`request_exclude_accepts_${channel}`, () => {
      expect(validateDraft({ kind: "exclude", channel, reason: "" }).ok).toBe(true);
    });
  }

  const bad = ["example", "http://www.youtube.com/@example", "https://example.com/@example", "@ab", "https://www.youtube.com/watch?v=x"];

describe("isChannelReference 채널 주소 꼬리", () => {
  it("request_channel_rejects_query_and_fragment_tail", () => {
    expect(isChannelReference("https://www.youtube.com/@abc?x=1")).toBe(false);
    expect(isChannelReference("https://www.youtube.com/@abc#frag")).toBe(false);
  });

  it("request_channel_accepts_bare_forms", () => {
    expect(isChannelReference("https://www.youtube.com/@abc")).toBe(true);
    expect(isChannelReference("https://www.youtube.com/@abc/")).toBe(true);
    expect(isChannelReference("@abc")).toBe(true);
  });
});
  for (const channel of bad) {
    it(`request_exclude_rejects_${channel}`, () => {
      const r = validateDraft({ kind: "exclude", channel, reason: "" });
      expect(r.ok).toBe(false);
      if (!r.ok) expect(r.field).toBe("channel");
    });
  }

  it("request_exclude_rejects_invisible_char_in_channel", () => {
    const r = validateDraft({ kind: "exclude", channel: "@exa​mple", reason: "" });
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.error).toBe("forbidden_content");
  });
});

describe("validateRequest 요청 전체", () => {
  it("request_full_rejects_unknown_key", () => {
    const r = validateRequest({ kind: "topic", topic: "등산", conditions: "", message: "", token: TOKEN, extra: 1 });
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.field).toBe("extra");
  });

  it("request_full_rejects_missing_token", () => {
    const r = validateRequest({ kind: "topic", topic: "등산", conditions: "", message: "" });
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.field).toBe("token");
  });

  it("request_full_rejects_unknown_kind", () => {
    expect(validateRequest({ kind: "other", token: TOKEN }).ok).toBe(false);
    expect(validateRequest(null).ok).toBe(false);
    expect(validateRequest([]).ok).toBe(false);
  });

  it("request_full_rejects_topic_key_on_exclude", () => {
    const r = validateRequest({ kind: "exclude", channel: "@example", reason: "", topic: "x", token: TOKEN });
    expect(r.ok).toBe(false);
  });
});
