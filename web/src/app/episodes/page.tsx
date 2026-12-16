import { EpisodeCard } from "@/components/EpisodeCard";
import { getSite } from "@/lib/data";

/** TOP10 편 목록. 자료가 없으면 빈 상태 글을 보인다. */
export default function EpisodesPage() {
  const site = getSite();
  return (
    <>
      <section className="border-b border-line bg-surface">
        <div className="mx-auto max-w-[1200px] px-6 py-10">
          <h1 className="font-serif text-3xl font-bold text-ink">TOP10 편</h1>
          <p className="mt-2 text-muted">주제와 조건으로 뽑은 채널 10개를 편마다 묶었습니다.</p>
        </div>
      </section>
      <div className="mx-auto max-w-[1200px] px-6 py-10">
        {site.episodes.length === 0 ? (
          <p className="rounded-2xl border border-dashed border-pink bg-pink-soft p-8 text-center text-muted">
            아직 공개된 TOP10 편이 없습니다.
          </p>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {site.episodes.map((episode) => (
              <EpisodeCard
                key={episode.key}
                episode={episode}
                bg={site.topics.find((t) => t.key === episode.topic)?.bg ?? ""}
                rankingPublic={site.ranking_public}
              />
            ))}
          </div>
        )}
      </div>
    </>
  );
}
