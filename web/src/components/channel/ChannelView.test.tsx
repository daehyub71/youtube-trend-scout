import { render, screen } from "@testing-library/react";
import path from "node:path";
import { describe, expect, it, vi } from "vitest";

import { ChannelView } from "@/components/channel/ChannelView";
import { getChannel, getSite, listChannelIds } from "@/lib/data";
import type { ChannelFile, SiteIndex } from "@/lib/types";

// Chart.js 는 jsdom 에서 캔버스를 쓸 수 없으므로 가짜로 바꾼다.
vi.mock("chart.js", () => {
  class Chart {
    static register() {}
    constructor() {}
    destroy() {}
  }
  const dummy = {};
  return {
    Chart,
    Filler: dummy,
    LinearScale: dummy,
    CategoryScale: dummy,
    LineController: dummy,
    LineElement: dummy,
    PointElement: dummy,
    Tooltip: dummy,
    BarController: dummy,
    BarElement: dummy,
  };
});

const FIXTURES = path.resolve(process.cwd(), "fixtures");

function load(): { site: SiteIndex; channel: ChannelFile } {
  const [firstId] = listChannelIds(FIXTURES);
  return { site: getSite(FIXTURES), channel: getChannel(firstId, FIXTURES) };
}

describe("채널 상세 · 숫자 칸", () => {
  it("수락 전: 네 번째 칸은 최근 업로드, 라벤더 안내 띠가 있다", () => {
    const { site, channel } = load();
    render(<ChannelView site={site} channel={channel} />);
    expect(screen.getByText("최근 업로드")).toBeInTheDocument();
    expect(screen.queryByText("업로드 주기")).not.toBeInTheDocument();
    expect(screen.getByText("수락 뒤에만 보이는 칸: 최근 10편 총 조회수 · 속한 편 순위")).toBeInTheDocument();
  });

  it("수락 뒤: 네 번째 칸은 업로드 주기, 라벤더 띠는 없다", () => {
    const { site, channel } = load();
    const ranked = { ...channel, upload_interval_days: 3.5 };
    render(<ChannelView site={{ ...site, ranking_public: true }} channel={ranked} />);
    expect(screen.getByText("업로드 주기")).toBeInTheDocument();
    expect(screen.getByText("약 3.5일마다")).toBeInTheDocument();
    expect(screen.queryByText("최근 업로드")).not.toBeInTheDocument();
    expect(screen.queryByText(/수락 뒤에만 보이는 칸/)).not.toBeInTheDocument();
  });

  it("공개 스위치가 꺼져 있으면 업로드 주기 값이 있어도 수락 전으로 본다", () => {
    const { site, channel } = load();
    render(<ChannelView site={site} channel={{ ...channel, upload_interval_days: 2 }} />);
    expect(screen.getByText("최근 업로드")).toBeInTheDocument();
    expect(screen.queryByText("약 2일마다")).not.toBeInTheDocument();
  });

  it("구독자가 null 이면 「비공개」", () => {
    const { site, channel } = load();
    render(<ChannelView site={site} channel={{ ...channel, subscribers: null }} />);
    expect(screen.getAllByText("비공개").length).toBeGreaterThan(0);
  });

  it("긴 영상이 70% 이상이면 「긴 영상 중심」", () => {
    const { site, channel } = load();
    render(<ChannelView site={site} channel={channel} />);
    expect(screen.getByText("긴 영상 중심")).toBeInTheDocument();
  });

  it("증가량 · 성장 · 증감 글은 어떤 모드에서도 싣지 않는다", () => {
    const { site, channel } = load();
    const { container, unmount } = render(<ChannelView site={site} channel={channel} />);
    expect(container.textContent).not.toMatch(/증가|성장|증감|growth|delta/i);
    unmount();
    render(<ChannelView site={{ ...site, ranking_public: true }} channel={{ ...channel, upload_interval_days: 4 }} />);
    expect(document.body.textContent).not.toMatch(/증가|성장|증감|growth|delta/i);
  });
});

describe("채널 상세 · 그래프 대체 표시", () => {
  it("추이가 2일치보다 적으면 그래프 대신 쌓이는 중 안내", () => {
    const { site, channel } = load();
    const thin = { ...channel, series: [channel.series[0]] };
    render(<ChannelView site={site} channel={thin} />);
    expect(screen.getByText("매일 숫자가 쌓이는 중입니다 (1일치)")).toBeInTheDocument();
  });

  it("「표로 보기」를 누르면 표가 보인다(같은 숫자)", async () => {
    const { site, channel } = load();
    const { default: userEvent } = await import("@testing-library/user-event");
    render(<ChannelView site={site} channel={channel} />);
    const toggles = screen.getAllByRole("button", { name: "표로 보기" });
    expect(toggles.length).toBe(2);
    await userEvent.click(toggles[0]);
    expect(screen.getByRole("button", { name: "표 접기" })).toBeInTheDocument();
    expect(screen.getAllByRole("table")[0]).toBeInTheDocument();
  });
});

describe("채널 상세 · 속한 편 소개 글", () => {
  const TAG = "채널 레이더 소개 · AI로 쓰고 자료 범위 안에서 검사한 글";
  const INTRO = "가짜 소개 문장입니다. 두 번째 문장도 가짜입니다. 실제 채널이 아닙니다.";

  it("편 소개 글이 있으면 글과 꼬리표가 보인다", () => {
    const { site, channel } = load();
    const withIntro = {
      ...channel,
      episodes: [{ key: "hiking-longform", title: "가짜 편", intro: INTRO }],
    };
    render(<ChannelView site={site} channel={withIntro} />);
    expect(screen.getByText(INTRO)).toBeInTheDocument();
    expect(screen.getByText(TAG)).toBeInTheDocument();
  });

  it("편 소개 글이 없으면 글도 꼬리표도 보이지 않는다", () => {
    const { site, channel } = load();
    const withoutIntro = {
      ...channel,
      episodes: [{ key: "hiking-longform", title: "가짜 편" }],
    };
    render(<ChannelView site={site} channel={withoutIntro} />);
    expect(screen.getByText("가짜 편 →")).toBeInTheDocument();
    expect(screen.queryByText(TAG)).not.toBeInTheDocument();
  });
});

describe("채널 상세 · 순서 (D50)", () => {
  it("숫자 칸 · 기준 자료 구역은 소개 · 최근 영상 · 속한 편 뒤에 온다", () => {
    const { site, channel } = load();
    const { container } = render(<ChannelView site={site} channel={channel} />);
    const intro = screen.getByText("소개");
    const recent = screen.getByText("최근 영상");
    const episodes = screen.getByText("속한 편");
    const basis = screen.getByRole("heading", { name: "선정 기준 자료" });
    const stat = screen.getByText("누적 조회수");
    expect(container.textContent).toContain("TOP10 편을 고를 때 쓴 공개 수치입니다. YouTube 공식 지표가 아닌 자체 정리입니다.");
    expect(intro.compareDocumentPosition(basis) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(recent.compareDocumentPosition(basis) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(episodes.compareDocumentPosition(basis) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(basis.compareDocumentPosition(stat) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("수락 전에도 기준 자료 구역 안에만 숫자 칸이 있다", () => {
    const { site, channel } = load();
    render(<ChannelView site={site} channel={channel} />);
    const basis = screen.getByRole("heading", { name: "선정 기준 자료" }).closest("section");
    expect(basis).not.toBeNull();
    expect(basis!.textContent).toContain("누적 조회수");
    expect(basis!.textContent).toContain("수락 뒤에만 보이는 칸");
  });
});
