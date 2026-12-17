import Link from "next/link";
import { Suspense } from "react";

import { Hero } from "@/components/Hero";
import { TopicAside } from "@/components/topic/TopicAside";
import { TopicBrowser } from "@/components/topic/TopicBrowser";
import { getSite, getTopic, listTopicKeys } from "@/lib/data";
import { formatAsof } from "@/lib/format";

// 정적 내보내기: 활성 주제 키만 미리 만든다. 목록에 없는 주소는 404.
export const dynamicParams = false;

/** 빌드 때 만들 주제 경로 목록. */
export function generateStaticParams() {
  return listTopicKeys().map((key) => ({ key }));
}

/**
 * 주제 화면: 머리(경로 · 제목 · 집계 시각) → 조건 칩 · 탭 · 채널 목록 + 오른쪽 빈 카드.
 *
 * @param props.params 주소의 주제 키.
 */
export default async function TopicPage({ params }: { params: Promise<{ key: string }> }) {
  const { key } = await params;
  const site = getSite();
  const topic = getTopic(key);
  const fieldLabel = site.fields.find((field) => field.key === topic.field)?.label ?? topic.field;

  return (
    <>
      <Hero bg={topic.bg || `/topic-bg/${key}.jpg`} size="md">
        <nav aria-label="경로" className="text-sm text-muted">
          <Link href="/topics/" className="hover:text-ink">
            주제
          </Link>
          {" › "}
          {fieldLabel}
          {" › "}
          <strong className="font-bold text-ink">{topic.label}</strong>
        </nav>
        <h1 className="font-serif text-4xl font-bold text-ink">{topic.label}</h1>
        <p className="tnum text-[15px] text-muted">
          추적 채널 {topic.channels.length} · 집계 {formatAsof(topic.asof)}
        </p>
      </Hero>
      <Suspense fallback={null}>
        <TopicBrowser topic={topic} rankingPublic={site.ranking_public} aside={<TopicAside topicKey={key} />} />
      </Suspense>
    </>
  );
}
