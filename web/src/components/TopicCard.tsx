import Link from "next/link";

import { formatAsof } from "@/lib/format";
import type { TopicEntry } from "@/lib/types";

/**
 * 주제 카드. 모든 주제는 배경 그림 띠를 가진다. 활성 주제는 링크, 준비 중 주제는 링크 없는 칸 + 「준비 중」 표식.
 *
 * @param props.topic 사이트 색인의 주제 항목.
 */
export function TopicCard({ topic }: { topic: TopicEntry }) {
  const active = topic.status === "active";
  const body = (
    <>
      {/* eslint-disable-next-line @next/next/no-img-element -- 정적 내보내기: 배경 그림은 public 의 정적 파일 */}
      <img src={topic.bg} alt="" loading="lazy" className="aspect-[16/7] w-full bg-pink-soft object-cover" />
      <div className="flex items-center justify-between gap-3 p-4">
        <h3 className="font-serif text-lg font-bold text-ink">{topic.label}</h3>
        {active ? (
          <span className="tnum text-xs text-muted">추적 채널 {topic.channel_count}</span>
        ) : (
          <span className="rounded-full bg-lavender-soft px-2.5 py-0.5 text-xs font-bold text-ink">준비 중</span>
        )}
      </div>
      {active && topic.asof ? <p className="px-4 pb-4 text-xs text-muted">기준 {formatAsof(topic.asof)}</p> : null}
    </>
  );

  if (!active) {
    return <article className="overflow-hidden rounded-2xl border border-line bg-surface opacity-80">{body}</article>;
  }
  return (
    <article className="overflow-hidden rounded-2xl border border-line bg-surface hover:border-pink">
      <Link href={`/topics/${topic.key}/`} className="block">
        {body}
      </Link>
    </article>
  );
}
