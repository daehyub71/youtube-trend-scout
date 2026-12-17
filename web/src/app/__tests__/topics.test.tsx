import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const params = { q: "" };

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(params.q ? `q=${encodeURIComponent(params.q)}` : ""),
}));

vi.mock("@/lib/data", async () => {
  const actual = await vi.importActual<typeof import("@/lib/data")>("@/lib/data");
  const root = (await import("node:path")).resolve(process.cwd(), "fixtures");
  return { ...actual, getSite: () => actual.getSite(root) };
});

import TopicsPage from "@/app/topics/page";

describe("주제 목록", () => {
  beforeEach(() => {
    params.q = "";
  });

  it("27개 주제 카드를 그린다", () => {
    const { container } = render(TopicsPage());
    expect(container.querySelectorAll("article")).toHaveLength(27);
  });

  it("집계 중인 주제를 맨 위 묶음에 한 번만 보인다", () => {
    render(TopicsPage());
    const active = screen.getByRole("heading", { name: "지금 집계 중" }).closest("section");
    expect(active).not.toBeNull();
    expect(active?.querySelector("a")?.getAttribute("href")).toMatch(/^\/topics\/[a-z-]+\/?$/);
    expect(screen.getAllByRole("heading", { name: "등산" })).toHaveLength(1);
  });

  it("q 값으로 주제 이름을 거른다", () => {
    params.q = "등산";
    const { container } = render(TopicsPage());
    expect(container.querySelectorAll("article")).toHaveLength(1);
    expect(screen.getByRole("heading", { name: "등산" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "캠핑/차박" })).toBeNull();
  });

  it("맞는 주제가 없으면 빈 상태 글을 보인다", () => {
    params.q = "없는주제";
    render(TopicsPage());
    expect(screen.getByText(/에 맞는 주제가 없습니다/)).toBeInTheDocument();
  });
});
