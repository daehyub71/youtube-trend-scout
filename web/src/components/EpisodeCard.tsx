import Link from "next/link";

import { Badge } from "@/components/Badge";
import { formatAsof } from "@/lib/format";
import type { EpisodeEntry } from "@/lib/types";

/**
 * TOP10 편 카드. 수락 전에는 「순위 공개 준비 중」 표식을 붙인다.
 *
 * @param props.episode 사이트 색인의 편 항목.
 * @param props.bg 주제 배경 그림 주소.
 * @param props.rankingPublic 수락 뒤 여부.
 */
export function EpisodeCard({ episode, bg, rankingPublic }: { episode: EpisodeEntry; bg: string; rankingPublic: boolean }) {
  return (
    <article className="overflow-hidden rounded-2xl border border-line bg-surface hover:border-pink">
      <Link href={`/episodes/${episode.key}/`} className="block">
        {bg ? (
          // eslint-disable-next-line @next/next/no-img-element -- 정적 내보내기: 배경 그림은 public 의 정적 파일
          <img src={bg} alt="" loading="lazy" className="aspect-[16/7] w-full bg-pink-soft object-cover" />
        ) : (
          <div aria-hidden="true" className="aspect-[16/7] w-full bg-pink-soft" />
        )}
        <div className="flex flex-col gap-2 p-5">
          {rankingPublic ? null : (
            <span className="self-start">
              <Badge variant="pending">순위 공개 준비 중</Badge>
            </span>
          )}
          <h3 className="font-serif text-xl font-bold text-ink">{episode.title}</h3>
          <p className="tnum text-sm text-muted">
            채널 {episode.channel_count}개 · 기준 {formatAsof(episode.asof)}
          </p>
        </div>
      </Link>
    </article>
  );
}
