import { EpisodeView } from "@/components/episode/EpisodeView";
import { getEpisode, getSite, listEpisodeKeys } from "@/lib/data";

// 정적 내보내기: 자료가 있는 편만 미리 만든다(없는 주소는 404).
export const dynamicParams = false;

/** 빌드 때 편 주소 목록을 만든다. */
export function generateStaticParams() {
  return listEpisodeKeys().map((key) => ({ key }));
}

/** TOP10 편 페이지. 표시 모드는 편과 사이트 자료에서만 정한다. */
export default async function EpisodePage({ params }: { params: Promise<{ key: string }> }) {
  const { key } = await params;
  const site = getSite();
  const episode = getEpisode(key);
  return <EpisodeView site={site} episode={episode} />;
}
