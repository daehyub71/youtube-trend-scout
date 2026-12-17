import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/lib/data", async () => {
  const actual = await vi.importActual<typeof import("@/lib/data")>("@/lib/data");
  const root = (await import("node:path")).resolve(process.cwd(), "fixtures");
  return {
    ...actual,
    getSite: () => actual.getSite(root),
    getTopic: (key: string) => actual.getTopic(key, root),
    listTopicKeys: () => actual.listTopicKeys(root),
    latestReportIssues: () => actual.latestReportIssues(root),
  };
});

import HomePage from "@/app/page";

describe("홈", () => {
  it("수락 전에는 최근 급성장 칩을 그리지 않는다", () => {
    render(HomePage());
    expect(screen.queryByText("최근 급성장")).not.toBeInTheDocument();
  });

  it("수락 전에는 순위 숫자를 그리지 않는다", () => {
    render(HomePage());
    expect(screen.queryByText("최근 10편 총 조회수")).not.toBeInTheDocument();
  });

  it("활성 주제 자료에 있는 조건 칩만 주제 화면 링크로 그린다", () => {
    render(HomePage());
    const link = screen.getByRole("link", { name: "여성 · 본인 표현" });
    expect(link).toHaveAttribute("href", expect.stringMatching(/^\/topics\/hiking\/?\?/));
    expect(link.getAttribute("href")).toContain("gender=female");
    expect(screen.getAllByRole("link", { name: /본인 표현/ }).length).toBeGreaterThan(1);
  });

  it("주제 둘러보기는 분야별 칸을 그리고 전체 링크를 보인다", () => {
    render(HomePage());
    expect(screen.getByRole("link", { name: /27개 전체/ })).toHaveAttribute("href", expect.stringMatching(/^\/topics\/?$/));
  });

  it("새로 뜨는 주제는 빈 상태 문구만 보이고 최신 월간호 칸은 가짜 자료의 달을 보여 준다", () => {
    render(HomePage());
    expect(screen.getByText(/주제 레이더를 준비하고 있습니다/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /최신 월간호/ })).toHaveAttribute("href", expect.stringMatching(/^\/reports\/?$/));
    expect(screen.getByRole("link", { name: /2026년 12월호/ })).toBeInTheDocument();
  });
});
