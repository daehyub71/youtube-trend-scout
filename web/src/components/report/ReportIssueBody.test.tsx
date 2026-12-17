import { render, screen } from "@testing-library/react";
import path from "node:path";
import { describe, expect, it, vi } from "vitest";

import { ReportIssueBody } from "@/components/report/ReportIssueBody";
import { hasOutsideSignals, monthText, naverReady } from "@/components/report/reportModel";
import { getIssue, getReportIndex, listReportIssues } from "@/lib/data";
import type { MonthlyIssue } from "@/lib/types";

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
  };
});

const FIXTURES = path.resolve(process.cwd(), "fixtures");

/** 가짜 월간호 한 호. */
function fakeIssue(): MonthlyIssue {
  return getIssue("2026-12", "hiking", FIXTURES);
}

/** 빈 조각을 모두 비운 호. */
function emptyIssue(): MonthlyIssue {
  return {
    ...fakeIssue(),
    weeks: [],
    new_channels: [],
    signals: { naver: null, news: [] },
  };
}

describe("월간호 본문 · 채워진 자료", () => {
  it("주별 화제 · 소재 묶음 · 새로 잡힌 채널 · 유튜브 밖 신호 제목이 보인다", () => {
    render(<ReportIssueBody issue={fakeIssue()} channelIds={[]} />);
    expect(screen.getByText("주별 화제")).toBeInTheDocument();
    expect(screen.getAllByText("2026-W50 주").length).toBeGreaterThan(0);
    expect(screen.getByText("소재 묶음")).toBeInTheDocument();
    expect(screen.getByText("새로 잡힌 채널")).toBeInTheDocument();
    expect(screen.getByText("유튜브 밖 신호")).toBeInTheDocument();
    expect(screen.getByText("출처: 네이버 데이터랩 검색어 트렌드")).toBeInTheDocument();
    expect(screen.getByText("가짜 기사 제목")).toBeInTheDocument();
  });

  it("주가 화제 없이 묶음만 있어도 그 주는 화제 칸에 나오지 않는다", () => {
    render(<ReportIssueBody issue={fakeIssue()} channelIds={[]} />);
    expect(screen.queryByText("2026-W51 주")).not.toBeInTheDocument();
  });

  it("영상 카드는 유튜브 링크를 가진다", () => {
    render(<ReportIssueBody issue={fakeIssue()} channelIds={[]} />);
    const links = screen.getAllByRole("link", { name: "가짜 산행 영상 1" });
    expect(links.length).toBeGreaterThan(0);
    for (const link of links) {
      expect(link).toHaveAttribute("href", "https://www.youtube.com/watch?v=fakeRep0001");
    }
  });

  it("채널 상세가 있는 채널만 링크가 되고 없으면 이름만 보인다", () => {
    render(<ReportIssueBody issue={fakeIssue()} channelIds={["UCfakeChannel00000000001"]} />);
    expect(screen.getByRole("link", { name: "가짜 산행 채널" })).toHaveAttribute(
      "href",
      expect.stringContaining("/channels/UCfakeChannel00000000001"),
    );
    expect(screen.queryByRole("link", { name: "가짜 새 채널" })).not.toBeInTheDocument();
    expect(screen.getByText("가짜 새 채널")).toBeInTheDocument();
  });

  it("순위 · 조회수 · 성장 글은 싣지 않는다", () => {
    const { container } = render(<ReportIssueBody issue={fakeIssue()} channelIds={[]} />);
    expect(container.textContent).not.toMatch(/성장|증가|증감|growth|delta|조회수|순위/);
  });

  it("추이 점이 2개 이상이면 그래프 자리(캔버스)가 있다", () => {
    const issue = fakeIssue();
    expect(naverReady(issue.signals.naver)).toBe(true);
    render(<ReportIssueBody issue={issue} channelIds={[]} />);
    expect(screen.getByRole("img", { name: "등산 검색어 추이" })).toBeInTheDocument();
  });
});

describe("월간호 본문 · 빈 조각", () => {
  it("빈 조각이 모두 비어도 죽지 않고 구역 제목이 하나도 보이지 않는다", () => {
    const { container } = render(<ReportIssueBody issue={emptyIssue()} channelIds={[]} />);
    expect(screen.queryByText("주별 화제")).not.toBeInTheDocument();
    expect(screen.queryByText("소재 묶음")).not.toBeInTheDocument();
    expect(screen.queryByText("새로 잡힌 채널")).not.toBeInTheDocument();
    expect(screen.queryByText("유튜브 밖 신호")).not.toBeInTheDocument();
    expect(container.querySelectorAll("article")).toHaveLength(0);
  });

  it("추이 점이 1개뿐이면 그래프 대신 안내 글", () => {
    const issue = fakeIssue();
    const thin = { ...issue, signals: { ...issue.signals, naver: { ...issue.signals.naver!, points: [["2026-12-10", 42.1]] as [string, number][] } } };
    expect(naverReady(thin.signals.naver)).toBe(false);
    render(<ReportIssueBody issue={thin} channelIds={[]} />);
    expect(screen.getByText("추이 점이 아직 부족합니다")).toBeInTheDocument();
    expect(screen.queryByRole("img", { name: "등산 검색어 추이" })).not.toBeInTheDocument();
  });

  it("기사만 있으면 신호 구역이 보이고 추이 출처는 없다", () => {
    const issue = emptyIssue();
    const newsOnly = { ...issue, signals: { naver: null, news: [{ title: "가짜 기사", url: "https://example.com/a", source: "가짜 언론", published: "2026-12-15" }] } };
    expect(hasOutsideSignals(newsOnly.signals)).toBe(true);
    render(<ReportIssueBody issue={newsOnly} channelIds={[]} />);
    expect(screen.getByText("가짜 기사")).toBeInTheDocument();
    expect(screen.queryByText(/출처: 네이버/)).not.toBeInTheDocument();
  });
});

describe("월간호 자료 읽기", () => {
  it("색인과 자료가 있는 호 목록을 읽고, 파일이 없으면 빈 색인", () => {
    expect(listReportIssues(FIXTURES)).toEqual([
      { month: "2026-12", topic: "hiking", name: "등산", title: "등산 · 2026년 12월호(시험)", published: "2027-01-02", test: true },
    ]);
    expect(getReportIndex(path.join(FIXTURES, "no-such-dir"))).toEqual({ issues: [] });
    expect(listReportIssues(path.join(FIXTURES, "no-such-dir"))).toEqual([]);
  });

  it("달 글은 2026-12 를 2026년 12월로 바꾼다", () => {
    expect(monthText("2026-12")).toBe("2026년 12월");
    expect(monthText("2027-01")).toBe("2027년 1월");
  });
});
