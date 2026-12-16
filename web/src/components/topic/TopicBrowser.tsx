"use client";

// 주제 화면 본문: 조건 칩 줄 · 탭(채널 · 최근 영상 · 새로 뜨는 채널 준비 중) · 채널 목록 · 오른쪽 칸.
// 주소 쿼리를 읽어 자료를 거른다. 수락 전에는 가나다순, 수락 뒤에는 최근 10편 총 조회수순.
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";

import { ChannelRow } from "@/components/ChannelRow";
import { Thumb } from "@/components/Thumb";
import { ConditionBar } from "@/components/topic/ConditionBar";
import {
  applyConditions,
  availableChips,
  parseConditions,
  sortChannels,
} from "@/lib/filter";
import { formatDate } from "@/lib/format";
import type { ChannelSummary, TopicFile, VideoLite } from "@/lib/types";

/** 처음 보이는 채널 줄 수. 나머지는 「더 보기」로 연다. */
const FIRST_COUNT = 12;
const MOBILE_QUERY = "(max-width: 480px)";

type TabKey = "channels" | "videos";

/** 휴대폰 폭이면 참. 첫 그림은 거짓으로 그리고 자리잡은 뒤 맞춘다(정적 내보내기). */
function useCompact(): boolean {
  const [compact, setCompact] = useState(false);
  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return;
    const query = window.matchMedia(MOBILE_QUERY);
    const sync = () => setCompact(query.matches);
    sync();
    query.addEventListener("change", sync);
    return () => query.removeEventListener("change", sync);
  }, []);
  return compact;
}

/** 탭 단추 스타일. 켜짐은 남청 바탕(DESIGN §3 U2). */
function tabClass(selected: boolean): string {
  return `rounded-full px-5 py-2 text-[15px] font-medium ${
    selected ? "bg-ink font-bold text-bg" : "text-muted hover:text-ink"
  }`;
}

/**
 * 주제 화면 본문.
 *
 * @param props.topic 주제 자료(수락 뒤 복사본이면 순위 칸이 있다).
 * @param props.rankingPublic 수락 뒤 여부(사이트 색인 ranking_public).
 * @param props.aside 오른쪽 칸(왜 뜨는지 · 소재 묶음 · 유튜브 밖 신호).
 */
export function TopicBrowser({
  topic,
  rankingPublic,
  aside,
}: {
  topic: TopicFile;
  rankingPublic: boolean;
  aside: ReactNode;
}) {
  const searchParams = useSearchParams();
  const pathname = usePathname();
  const compact = useCompact();
  const [tab, setTab] = useState<TabKey>("channels");
  const [expanded, setExpanded] = useState(false);

  const conditions = parseConditions(new URLSearchParams(searchParams.toString()));
  const chips = availableChips(topic.channels, rankingPublic);
  const matched = applyConditions(topic.channels, conditions, topic.asof, rankingPublic);
  const channels = sortChannels(matched, rankingPublic);
  const shown = expanded ? channels : channels.slice(0, FIRST_COUNT);
  const hiddenCount = channels.length - shown.length;

  const videos = matched
    .filter((channel): channel is ChannelSummary & { latest_video: VideoLite } => channel.latest_video !== null)
    .map((channel) => ({ channel, video: channel.latest_video }))
    .sort((a, b) => Date.parse(b.video.published_at) - Date.parse(a.video.published_at));

  const emptyState = (
    <p className="rounded-2xl border border-line bg-surface px-5 py-8 text-center text-muted">
      조건에 맞는 채널이 없습니다 — <Link href={pathname} scroll={false} className="font-bold text-teal">조건 지우기</Link>
    </p>
  );

  return (
    <>
      <ConditionBar chips={chips} />
      <div className="mx-auto flex max-w-[1200px] flex-col gap-7 px-6 py-7 md:flex-row">
        <div className="min-w-0 flex-1">
          <div role="tablist" aria-label="주제 보기" className="inline-flex gap-1 rounded-full border border-line bg-surface p-1">
            <button
              type="button"
              role="tab"
              id="tab-channels"
              aria-selected={tab === "channels"}
              aria-controls="panel-channels"
              className={tabClass(tab === "channels")}
              onClick={() => setTab("channels")}
            >
              채널
            </button>
            <button
              type="button"
              role="tab"
              id="tab-videos"
              aria-selected={tab === "videos"}
              aria-controls="panel-videos"
              className={tabClass(tab === "videos")}
              onClick={() => setTab("videos")}
            >
              최근 영상
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={false}
              aria-disabled="true"
              disabled
              title="매일 숫자가 쌓이면 열립니다"
              className="cursor-not-allowed rounded-full px-5 py-2 text-[15px] text-muted/60"
            >
              새로 뜨는 채널
            </button>
          </div>

          {tab === "channels" ? (
            <div id="panel-channels" role="tabpanel" aria-labelledby="tab-channels" className="mt-5 flex flex-col gap-3">
              <p className="text-[15px] text-ink">
                <strong>조건에 맞는 채널 {channels.length}</strong>
                {rankingPublic ? " · 최근 10편 총 조회수순" : " · 가나다순"}
              </p>
              {channels.length === 0 ? (
                emptyState
              ) : (
                <>
                  <ul className="rounded-2xl border border-line bg-surface px-5">
                    {shown.map((channel) => (
                      <ChannelRow key={channel.channel_id} channel={channel} compact={compact} />
                    ))}
                  </ul>
                  {hiddenCount > 0 ? (
                    <button
                      type="button"
                      onClick={() => setExpanded(true)}
                      className="self-center rounded-full border border-ink bg-surface px-5 py-2 text-sm font-bold text-ink hover:bg-pink-soft"
                    >
                      {hiddenCount}개 더 보기
                    </button>
                  ) : null}
                </>
              )}
              <p className="text-xs text-muted">숫자는 유튜브 공개 수치 · 공식 순위가 아닙니다</p>
            </div>
          ) : (
            <div id="panel-videos" role="tabpanel" aria-labelledby="tab-videos" className="mt-5 flex flex-col gap-3">
              <p className="text-[15px] text-ink">
                <strong>최근 영상 {videos.length}</strong> · 새 영상순
              </p>
              {videos.length === 0 ? (
                emptyState
              ) : (
                <ul className="grid gap-3 sm:grid-cols-2">
                  {videos.map(({ channel, video }) => (
                    <li key={video.video_id}>
                      <a
                        href={`https://www.youtube.com/watch?v=${video.video_id}`}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="card flex flex-col gap-2 rounded-2xl border border-line bg-surface p-3 text-ink hover:border-pink"
                      >
                        <Thumb videoId={video.video_id} title={video.title} />
                        <span className="font-bold leading-snug">{video.title}</span>
                        <span className="text-xs text-muted">
                          {channel.title} · {formatDate(video.published_at)}
                        </span>
                      </a>
                    </li>
                  ))}
                </ul>
              )}
              <p className="text-xs text-muted">숫자는 유튜브 공개 수치 · 공식 순위가 아닙니다</p>
            </div>
          )}
        </div>
        <aside aria-label="주제 보조 정보" className="shrink-0 md:w-[300px]">
          {aside}
        </aside>
      </div>
    </>
  );
}
