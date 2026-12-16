import { render, screen, within } from "@testing-library/react";
import path from "node:path";
import { describe, expect, it } from "vitest";

import { EpisodeView } from "@/components/episode/EpisodeView";
import { getEpisode, getSite } from "@/lib/data";
import { compactCount } from "@/lib/format";
import { rankedEpisode } from "@/lib/fixtures-ranked";
import type { EpisodeFile, SiteIndex } from "@/lib/types";

const FIXTURES = path.resolve(process.cwd(), "fixtures");

/** 순위 칸이 있는 자료 + 공개 스위치 켠 사이트. */
function rankedSetup(): { site: SiteIndex; episode: EpisodeFile } {
  return {
    site: { ...getSite(FIXTURES), ranking_public: true },
    episode: rankedEpisode(getEpisode("hiking-longform", FIXTURES)),
  };
}

/** 본문 글자 중 숫자만 있는 칸(순위 숫자 후보). */
function bareNumerals(container: HTMLElement): string[] {
  return Array.from(container.querySelectorAll("*"))
    .filter((el) => el.children.length === 0 && /^\d{1,2}$/.test(el.textContent ?? ""))
    .map((el) => el.textContent ?? "");
}

describe("편 페이지 · 수락 전 모드", () => {
  const site = getSite(FIXTURES);
  const episode = getEpisode("hiking-longform", FIXTURES);

  it("순위 칸 숫자가 없고 「순위 공개 준비 중」 표식 · 안내 띠가 보인다", () => {
    const { container } = render(<EpisodeView site={site} episode={episode} />);
    expect(screen.getByText("순위 공개 준비 중")).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent("순위는 데이터 정책 확인 뒤 공개됩니다");
    expect(bareNumerals(container)).toEqual([]);
    expect(screen.queryByText("최근 10편 총 조회수")).not.toBeInTheDocument();
    expect(screen.queryByText("TOP10")).not.toBeInTheDocument();
  });

  it("채널은 가나다순으로 나온다(입력 순서를 뒤집어도)", () => {
    const reversed = { ...episode, channels: [...episode.channels].reverse() };
    const { container } = render(<EpisodeView site={site} episode={reversed} />);
    const list = container.querySelector("ul") as HTMLElement;
    const titles = within(list)
      .getAllByRole("link")
      .map((a) => a.textContent);
    const expected = [...episode.channels.map((c) => c.title)].sort((a, b) => a.localeCompare(b, "ko"));
    expect(titles).toEqual(expected);
  });

  it("수락 전 모드는 순위 키가 자료에 있어도 순위를 그리지 않는다", () => {
    const { container } = render(<EpisodeView site={site} episode={rankedEpisode(episode)} />);
    expect(bareNumerals(container)).toEqual([]);
    expect(screen.queryByText("최근 10편 총 조회수")).not.toBeInTheDocument();
    expect(screen.queryByText(/차이가 5% 안/)).not.toBeInTheDocument();
  });

  it("예비 채널은 토글 뒤에 숨기고, 최근 영상 펼침에는 제목 · 공개일이 있다", () => {
    render(<EpisodeView site={site} episode={episode} />);
    expect(screen.getByRole("button", { name: "예비 채널까지 보기" })).toBeInTheDocument();
    expect(screen.getByText("채널별 최근 영상 목록 펼치기 — 제목 · 공개일")).toBeInTheDocument();
    expect(screen.getByText("제외 요청으로 받습니다", { exact: false }).closest("p")).toBeInTheDocument();
  });
});

describe("편 페이지 · 수락 뒤 모드", () => {
  it("순위 숫자가 1위부터 순서대로 나온다", () => {
    const { site, episode } = rankedSetup();
    const { container } = render(<EpisodeView site={site} episode={episode} />);
    expect(screen.getByText("자체 집계 · 12-15 06:30")).toBeInTheDocument();
    const rows = Array.from(container.querySelectorAll("table tbody tr")).map((tr) => tr.querySelector("td")?.textContent);
    expect(rows).toEqual(["1", "2", "3", "4", "5", "6", "7", "8", "9", "10"]);
    const ordered = [...episode.channels].sort((a, b) => (a.rank ?? 0) - (b.rank ?? 0)).map((c) => c.title);
    const linkTitles = Array.from(container.querySelectorAll("ol, ul"))
      .find((el) => el.querySelector("span.text-accent"))
      ?.querySelectorAll("li a");
    expect(Array.from(linkTitles ?? []).map((a) => a.textContent)).toEqual(ordered);
  });

  it("선정 기준 · 대상 · 집계 3칸과 공식 순위 아님 문구", () => {
    const { site, episode } = rankedSetup();
    render(<EpisodeView site={site} episode={episode} />);
    expect(screen.getByText("선정 기준")).toBeInTheDocument();
    expect(screen.getByText("대상")).toBeInTheDocument();
    expect(screen.getByText("집계")).toBeInTheDocument();
    expect(screen.getByText("자체 집계 · 공식 순위 아님")).toBeInTheDocument();
    expect(screen.queryByText("순위 공개 준비 중")).not.toBeInTheDocument();
  });

  it("접전 짝은 청록 띠에 「차이가 5% 안」 문구로 나온다", () => {
    const { site, episode } = rankedSetup();
    const first = episode.channels.find((c) => c.rank === 1);
    const second = episode.channels.find((c) => c.rank === 2);
    if (!first || !second) throw new Error("순위 1·2위 채널이 필요하다");
    second.close_call_with = [first.channel_id];
    render(<EpisodeView site={site} episode={episode} />);
    expect(screen.getByText(/1위와 2위는 차이가 5% 안입니다/)).toBeInTheDocument();
  });

  it("접전이 없으면 접전 띠를 그리지 않는다", () => {
    const { site, episode } = rankedSetup();
    const clean = { ...episode, channels: episode.channels.map((c) => ({ ...c, close_call_with: [] })) };
    render(<EpisodeView site={site} episode={clean} />);
    expect(screen.queryByText(/차이가 5% 안/)).not.toBeInTheDocument();
  });

  it("집계 표 펼침에 순위 · 채널 · 총 조회수 · 구독자 열이 있다", () => {
    const { site, episode } = rankedSetup();
    render(<EpisodeView site={site} episode={episode} />);
    const table = screen.getByRole("table");
    expect(within(table).getByRole("columnheader", { name: "최근 10편 총 조회수" })).toBeInTheDocument();
    expect(within(table).getByRole("columnheader", { name: "구독자" })).toBeInTheDocument();
    const top = episode.channels.find((c) => c.rank === 1) as NonNullable<(typeof episode.channels)[number]>;
    expect(within(table).getByText(`${compactCount(top.total_views_recent as number)}회`)).toBeInTheDocument();
  });
});
