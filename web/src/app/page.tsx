import Link from "next/link";
import type { ReactNode } from "react";

import { EpisodeCard } from "@/components/EpisodeCard";
import { Hero } from "@/components/Hero";
import { ConditionChips, type ConditionChipItem } from "@/components/home/ConditionChips";
import { monthText } from "@/components/report/reportModel";
import { getSite, getTopic, latestReportIssues, listTopicKeys } from "@/lib/data";
import { availableChips, toQuery, type Conditions } from "@/lib/filter";
import type { TopicEntry } from "@/lib/types";

/** 최신 편이 없을 때의 배경 · 조건 칩 주제. */
const FALLBACK_TOPIC = "hiking";
const FALLBACK_BG = `/topic-bg/${FALLBACK_TOPIC}.jpg`;

const SUBS_LABEL = {
  lt1: "구독자 1만 미만",
  "1to10": "1~10만",
  gte10: "10만+",
} as const;

/** 빈 자리 카드(점선). 준비 중 · 요청 입구에 쓴다. */
function DashedCard({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-[18px] border-[1.5px] border-dashed border-pink bg-pink-soft p-6 text-center text-sm text-muted">
      <strong className="text-ink">{title}</strong>
      {children}
    </div>
  );
}

/**
 * 홈: 최신 편 주제 배경 머리 · 조건으로 찾기 칩 · 최신 TOP10 편 · 주제 둘러보기 · 새로 뜨는 주제 · 주간 리포트.
 */
export default function HomePage() {
  const site = getSite();
  const latest = latestReportIssues();
  const activeCount = site.topics.filter((t) => t.status === "active").length;
  const newest = site.episodes[0];
  const newestTopic: TopicEntry | undefined = site.topics.find((t) => t.key === newest?.topic);
  const heroBg = newestTopic?.bg ?? FALLBACK_BG;
  const chipTopic = newest?.topic ?? FALLBACK_TOPIC;

  // 칩은 활성 주제 자료에 실제로 있는 값만 보인다.
  const channels = listTopicKeys().flatMap((key) => getTopic(key).channels);
  const chips = availableChips(channels, site.ranking_public);

  const chipItems: ConditionChipItem[] = [];
  const add = (label: string, conditions: Conditions) => {
    chipItems.push({ label, href: `/topics/${chipTopic}/?${toQuery(conditions)}` });
  };
  for (const bucket of chips.subs) add(SUBS_LABEL[bucket], { subs: bucket });
  if (chips.fresh) add("신생 채널", { fresh: true });
  if (chips.longForm) add("긴 영상 중심", { longForm: true });
  if (chips.rising) add("최근 급성장", { rising: true });
  for (const g of chips.gender) add(`${g.label} · 본인 표현`, { gender: g.value });
  for (const a of chips.age) add(`${a.label} · 본인 표현`, { age: a.value });
  for (const g of chips.group) add(`${g.label} · 본인 표현`, { group: g.value });

  // 분야 열 7개, 열마다 주제 2개 — 집계 중인 주제를 앞에.
  const columns = site.fields.map((field) => ({
    field,
    topics: site.topics
      .filter((t) => t.field === field.key)
      .sort((a, b) => Number(b.status === "active") - Number(a.status === "active"))
      .slice(0, 2),
  }));
  // 최신 편 하나는 크게, 다음 두 편은 옆에. 모자라면 빈 자리 카드.
  const nextEpisodes = site.episodes.slice(1, 3);
  const bgOf = (topicKey: string) => site.topics.find((t) => t.key === topicKey)?.bg ?? FALLBACK_BG;

  return (
    <>
      <Hero bg={heroBg} size="lg">
        <span className="inline-flex w-fit items-center gap-2 rounded-full border border-line bg-white/75 px-3.5 py-1.5 text-sm font-bold text-accent">
          ● 매일 06:30 갱신 · {activeCount}개 주제 집계 중
        </span>
        <h1 className="font-serif text-4xl font-bold leading-tight text-ink sm:text-5xl">
          요즘 뜨는 채널을
          <br />
          주제와 조건으로
        </h1>
        <p className="max-w-xl text-lg text-muted">
          「요즘 뜨는 AI 활용 유튜버」 「요즘 뜨는 책 리뷰 유튜버」처럼 주제를 고르고 조건을 붙이면, 공개 수치로 직접 모은 채널이 나옵니다.
        </p>
        <div className="mb-14 mt-2 flex flex-wrap gap-3">
          <Link href="/topics/" className="whitespace-nowrap rounded-full bg-accent px-6 py-3 font-bold text-white hover:bg-accent-strong">
            주제 고르기
          </Link>
          {newest ? (
            <Link
              href={`/episodes/${newest.key}/`}
              className="whitespace-nowrap rounded-full border-[1.5px] border-ink bg-surface px-5 py-3 font-bold text-ink"
            >
              최신 TOP10 편
            </Link>
          ) : null}
        </div>
      </Hero>

      <div className="relative z-10 mx-auto -mt-14 flex max-w-[1200px] flex-col gap-12 px-6 pb-16">
        <section aria-labelledby="home-find" className="flex flex-col gap-4 rounded-[20px] border border-line bg-surface p-6 shadow-[0_12px_32px_rgba(30,42,51,0.08)]">
          <div className="flex flex-wrap items-baseline justify-between gap-3">
            <h2 id="home-find" className="text-xl font-bold">
              조건으로 찾기
            </h2>
            <span className="text-sm text-muted">성별 · 연령대는 채널이 직접 밝힌 표현만 씁니다</span>
          </div>
          <ConditionChips items={chipItems} />
        </section>

        <section aria-labelledby="home-latest" className="flex flex-col gap-4">
          <div className="flex items-baseline justify-between">
            <h2 id="home-latest" className="text-2xl font-bold">
              최신 TOP10 편
            </h2>
            <Link href="/episodes/" className="text-sm font-bold text-teal">
              모두 보기 →
            </Link>
          </div>
          <div className="grid gap-4 md:grid-cols-[2fr_1fr_1fr]">
            {newest ? (
              <EpisodeCard episode={newest} bg={heroBg} rankingPublic={site.ranking_public} />
            ) : (
              <DashedCard title="첫 편을 준비하고 있습니다">주제 레이더 후보에서 고릅니다</DashedCard>
            )}
            {nextEpisodes.map((episode) => (
              <EpisodeCard key={episode.key} episode={episode} bg={bgOf(episode.topic)} rankingPublic={site.ranking_public} />
            ))}
            {nextEpisodes.length < 1 ? <DashedCard title="다음 편 준비 중">주제 레이더 후보에서 고릅니다</DashedCard> : null}
            {nextEpisodes.length < 2 ? (
              <DashedCard title="보고 싶은 주제가 있나요?">
              <Link href="/about/#request" className="font-bold text-teal">
                  주제 요청하기 →
                </Link>
              </DashedCard>
            ) : null}
          </div>
        </section>

        <section aria-labelledby="home-topics" className="flex flex-col gap-4">
          <div className="flex items-baseline justify-between">
            <h2 id="home-topics" className="text-2xl font-bold">
              주제 둘러보기
            </h2>
            <Link href="/topics/" className="text-sm font-bold text-teal">
              {site.topics.length}개 전체 →
            </Link>
          </div>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4 lg:grid-cols-7">
            {columns.map(({ field, topics }) => (
              <div key={field.key} className="flex flex-col gap-2">
                <p className="text-xs font-bold text-muted">{field.label}</p>
                {topics.map((topic) => (
                  <TopicMini key={topic.key} topic={topic} />
                ))}
              </div>
            ))}
          </div>
        </section>

        <div className="grid gap-4 md:grid-cols-2">
          <section aria-labelledby="home-rising" className="flex flex-col gap-3 rounded-[18px] border border-line bg-surface p-6">
            <h2 id="home-rising" className="text-lg font-bold">
              새로 뜨는 주제
            </h2>
            <p className="text-sm text-muted">주제 레이더를 준비하고 있습니다 — 검색 관심도 신호가 모이면 여기에 보입니다</p>
          </section>
          <Link href="/reports/" className="flex flex-col gap-3 rounded-[18px] border border-line bg-pink-soft p-6 hover:border-pink">
            <span className="text-sm font-bold text-accent">최신 월간호</span>
            <strong className="text-lg text-ink">
              {latest.length > 0 ? `${monthText(latest[0].month)}호 · 주제 ${latest.length}개` : "첫 월간호 준비 중"}
            </strong>
            <span className="text-sm font-bold text-teal">월간호 보기 →</span>
          </Link>
        </div>
      </div>
    </>
  );
}

/** 홈 주제 둘러보기의 작은 칸. 활성 주제만 링크, 준비 중은 링크 없이 흐리게. */
function TopicMini({ topic }: { topic: TopicEntry }) {
  const inner = (
    <>
      {/* eslint-disable-next-line @next/next/no-img-element -- 정적 내보내기: 배경 그림은 public 의 정적 파일 */}
      <img src={topic.bg} alt="" loading="lazy" className="aspect-[16/9] w-full rounded-lg bg-pink-soft object-cover" />
      <span className="px-1 text-sm font-bold text-ink">{topic.label}</span>
    </>
  );
  if (topic.status !== "active") {
    return <div className="flex flex-col gap-1.5 rounded-xl border border-line bg-surface p-2 opacity-70">{inner}</div>;
  }
  return (
    <Link href={`/topics/${topic.key}/`} className="flex flex-col gap-1.5 rounded-xl border border-line bg-surface p-2 hover:border-pink">
      {inner}
    </Link>
  );
}
