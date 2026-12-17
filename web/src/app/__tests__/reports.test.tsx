import { render, screen } from "@testing-library/react";
import path from "node:path";
import { describe, expect, it, vi } from "vitest";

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

vi.mock("@/lib/data", async () => {
  const actual = await vi.importActual<typeof import("@/lib/data")>("@/lib/data");
  const root = path.resolve(process.cwd(), "fixtures");
  return {
    ...actual,
    getSite: () => actual.getSite(root),
    listReportIssues: () => actual.listReportIssues(root),
    getIssue: (month: string, topic: string) => actual.getIssue(month, topic, root),
    listChannelIds: () => actual.listChannelIds(root),
  };
});

import ReportIssuePage from "@/app/reports/[month]/[topic]/page";
import ReportsPage from "@/app/reports/page";

describe("월간호 목록 화면", () => {
  it("머리말과 달별 묶음, 주제 카드(가짜 자료)를 보인다", () => {
    render(ReportsPage());
    expect(screen.getByRole("heading", { name: "월간호" })).toBeInTheDocument();
    expect(screen.getByText("주제별 월간호 — 매달 초에 지난달 자료로 냅니다")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "2026년 12월호" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /등산 · 2026년 12월호\(시험\)/ })).toHaveAttribute(
      "href",
      expect.stringMatching(/^\/reports\/2026-12\/hiking\/?$/),
    );
    expect(screen.getByText("시험호")).toBeInTheDocument();
  });
});

describe("월간호 한 호 화면", () => {
  it("머리(제목 · 기간 · 안내)와 본문 구역을 보인다", async () => {
    const element = await ReportIssuePage({ params: Promise.resolve({ month: "2026-12", topic: "hiking" }) });
    render(element);
    expect(screen.getByRole("heading", { level: 1, name: "등산 · 2026년 12월호(시험)" })).toBeInTheDocument();
    expect(screen.getByText(/2026-12-01 ~ 2026-12-31/)).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent("가짜 자료입니다");
    expect(screen.getByText("주별 화제")).toBeInTheDocument();
    expect(screen.getByText("유튜브 밖 신호")).toBeInTheDocument();
  });
});
