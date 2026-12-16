import { fireEvent, render, screen, within } from "@testing-library/react";
import path from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { rankedTopic } from "@/lib/fixtures-ranked";
import { getTopic } from "@/lib/data";
import { compactCount } from "@/lib/format";
import { applyConditions, type Conditions } from "@/lib/filter";
import type { TopicFile } from "@/lib/types";

import { toggleCondition } from "./ConditionBar";
import { TopicBrowser } from "./TopicBrowser";

// next/navigation 은 테스트마다 주소 쿼리 · 호출 기록을 바꿔 쓸 수 있게 가린다.
const nav = vi.hoisted(() => ({
  params: new URLSearchParams(),
  pathname: "/topics/hiking/",
  replace: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useSearchParams: () => nav.params,
  usePathname: () => nav.pathname,
  useRouter: () => ({ replace: nav.replace }),
}));

const FIXTURES = path.resolve(process.cwd(), "fixtures");
const before: TopicFile = getTopic("hiking", FIXTURES);

/** 채널 목록 안 채널 이름 링크를 화면 순서대로 모은다. */
function rowTitles(): string[] {
  return screen
    .getAllByRole("link")
    .filter((link) => link.getAttribute("href")?.startsWith("/channels/"))
    .map((link) => link.textContent ?? "");
}

function renderBrowser(topic: TopicFile, rankingPublic: boolean) {
  return render(<TopicBrowser topic={topic} rankingPublic={rankingPublic} aside={<p>오른쪽 칸</p>} />);
}

beforeEach(() => {
  nav.params = new URLSearchParams();
  nav.replace.mockReset();
});

describe("TopicBrowser — 수락 전(before)", () => {
  it("순위 숫자 · 최근 10편 총 조회수 글을 그리지 않고 가나다순으로 정렬한다", () => {
    renderBrowser(before, false);
    expect(screen.queryByText("최근 10편 총 조회수")).not.toBeInTheDocument();
    expect(screen.queryByText(/최근 10편 총 조회수순/)).not.toBeInTheDocument();
    expect(screen.getByText(/가나다순/)).toBeInTheDocument();
    // 목록 첫 12줄 안에서 제목 가나다순
    const titles = rowTitles();
    const expected = [...titles].sort((a, b) => a.localeCompare(b, "ko"));
    expect(titles).toEqual(expected);
    expect(titles.length).toBe(12);
  });

  it("「최근 급성장」 칩은 수락 전에는 보이지 않는다", () => {
    renderBrowser(before, false);
    expect(screen.queryByRole("button", { name: "최근 급성장" })).not.toBeInTheDocument();
  });

  it("새로 뜨는 채널 탭은 준비 중 표시로 비활성", () => {
    renderBrowser(before, false);
    const tab = screen.getByRole("tab", { name: "새로 뜨는 채널" });
    expect(tab).toBeDisabled();
    expect(tab).toHaveAttribute("title", "매일 숫자가 쌓이면 열립니다");
  });

  it("12줄을 넘으면 더 보기로 나머지를 연다", () => {
    // 가짜 자료는 12채널뿐이라 id 만 바꾼 복사본 3채널을 붙여 15채널로 만든다
    const extra = before.channels.slice(0, 3).map((c, i) => ({
      ...c,
      channel_id: `${c.channel_id}-copy${i}`,
      title: `${c.title} 복사${i}`,
    }));
    const longer: TopicFile = { ...before, channels: [...before.channels, ...extra] };
    renderBrowser(longer, false);
    expect(rowTitles().length).toBe(12);
    fireEvent.click(screen.getByRole("button", { name: "3개 더 보기" }));
    expect(rowTitles().length).toBe(15);
  });
});

describe("TopicBrowser — 수락 뒤(ranked)", () => {
  const ranked = rankedTopic(before);

  it("최근 10편 총 조회수순으로 정렬하고 순위 · 총 조회수를 그린다", () => {
    renderBrowser(ranked, true);
    expect(screen.getByText(/최근 10편 총 조회수순/)).toBeInTheDocument();
    expect(screen.getAllByText("최근 10편 총 조회수").length).toBeGreaterThan(0);
    const ordered = [...ranked.channels].sort((a, b) => (a.rank ?? 0) - (b.rank ?? 0));
    expect(rowTitles()[0]).toBe(ordered[0].title);
    expect(screen.getByText(`${compactCount(ordered[0].total_views_recent as number)}회`)).toBeInTheDocument();
  });

  it("「최근 급성장」 칩이 보인다", () => {
    renderBrowser(ranked, true);
    expect(screen.getByRole("button", { name: "최근 급성장" })).toBeInTheDocument();
  });
});

describe("ConditionBar 칩 · 주소 쿼리", () => {
  it("구독자 칩을 누르면 주소 쿼리가 바뀌고 scroll 은 끈다", () => {
    renderBrowser(before, false);
    fireEvent.click(screen.getByRole("button", { name: "1~10만" }));
    expect(nav.replace).toHaveBeenCalledWith("/topics/hiking/?subs=1to10", { scroll: false });
  });

  it("주소의 구독자 칩이 켜져 있으면 그 버킷만 남긴다", () => {
    nav.params = new URLSearchParams("subs=1to10");
    renderBrowser(before, false);
    expect(screen.getByRole("button", { name: "1~10만" })).toHaveAttribute("aria-pressed", "true");
    const expected = applyConditions(before.channels, { subs: "1to10" }, before.asof, false).length;
    expect(screen.getByText(`조건에 맞는 채널 ${expected}`)).toBeInTheDocument();
  });

  it("본인 표현 칩은 속성 태그만 보고 거른다", () => {
    nav.params = new URLSearchParams("age=40s");
    renderBrowser(before, false);
    const expected = before.channels.filter((c) =>
      c.attributes.some((a) => a.attr === "age" && a.value === "40s"),
    ).length;
    expect(screen.getByRole("button", { name: "40대 · 본인 표현" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText(`조건에 맞는 채널 ${expected}`)).toBeInTheDocument();
  });

  it("조건에 맞는 채널이 없으면 빈 상태와 조건 지우기 링크를 보인다", () => {
    nav.params = new URLSearchParams("subs=gte10&age=20s");
    renderBrowser(before, false);
    const empty = screen.getByText(/조건에 맞는 채널이 없습니다/);
    expect(within(empty.parentElement as HTMLElement).getByRole("link", { name: "조건 지우기" })).toBeInTheDocument();
  });
});

describe("toggleCondition", () => {
  it("구독자 칩은 한 개만 고르고 같은 칩을 다시 누르면 푼다", () => {
    const first = toggleCondition({}, { kind: "subs", value: "lt1" });
    expect(first.subs).toBe("lt1");
    expect(toggleCondition(first, { kind: "subs", value: "gte10" }).subs).toBe("gte10");
    expect(toggleCondition(first, { kind: "subs", value: "lt1" }).subs).toBeUndefined();
  });

  it("속성 칩은 같은 속성의 다른 값을 바꾸고 flag 는 건드리지 않는다", () => {
    const start: Conditions = { fresh: true, age: "30s" };
    const next = toggleCondition(start, { kind: "attr", attr: "age", value: "40s" });
    expect(next).toEqual({ fresh: true, age: "40s" });
  });
});

describe("TopicBrowser 최근 영상 탭", () => {
  it("최근 영상을 새 순서로 보여 주고 유튜브 시청 링크를 연다", () => {
    renderBrowser(before, false);
    fireEvent.click(screen.getByRole("tab", { name: "최근 영상" }));
    const links = screen
      .getAllByRole("link")
      .filter((link) => link.getAttribute("href")?.startsWith("https://www.youtube.com/watch?v="));
    expect(links.length).toBe(before.channels.filter((c) => c.latest_video).length);
    for (const link of links) {
      expect(link).toHaveAttribute("target", "_blank");
      expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"));
    }
    const dates = before.channels
      .filter((c) => c.latest_video)
      .map((c) => Date.parse(c.latest_video!.published_at))
      .sort((a, b) => b - a);
    const newest = before.channels.find((c) => c.latest_video && Date.parse(c.latest_video.published_at) === dates[0]);
    expect(links[0]).toHaveAttribute("href", `https://www.youtube.com/watch?v=${newest?.latest_video?.video_id}`);
  });
});
