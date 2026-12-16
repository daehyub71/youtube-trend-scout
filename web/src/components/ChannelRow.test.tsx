import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { getEpisode } from "@/lib/data";
import { rankedEpisode } from "@/lib/fixtures-ranked";
import path from "node:path";

import { ChannelRow } from "./ChannelRow";

const FIXTURES = path.resolve(process.cwd(), "fixtures");

describe("ChannelRow", () => {
  const before = getEpisode("hiking-longform", FIXTURES).channels[0];

  it("수락 전에는 순위 · 최근 10편 평균 글을 그리지 않는다", () => {
    render(
      <ul>
        <ChannelRow channel={before} />
      </ul>,
    );
    expect(screen.queryByText("최근 10편 평균")).not.toBeInTheDocument();
    expect(screen.getByText(before.title)).toBeInTheDocument();
    expect(screen.getByText("본인 표현 · 여성")).toBeInTheDocument();
  });

  it("수락 뒤 복사본에는 순위 · 최근 10편 평균을 그린다", () => {
    const ranked = rankedEpisode(getEpisode("hiking-longform", FIXTURES)).channels[0];
    render(
      <ul>
        <ChannelRow channel={ranked} />
      </ul>,
    );
    expect(screen.getByText("최근 10편 평균")).toBeInTheDocument();
    expect(screen.getByText("1")).toBeInTheDocument();
  });
});
