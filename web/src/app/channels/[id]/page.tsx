import { ChannelView } from "@/components/channel/ChannelView";
import { getChannel, getSite, listChannelIds } from "@/lib/data";

// 정적 내보내기: 자료가 있는 채널만 미리 만든다(없는 주소는 404).
export const dynamicParams = false;

/** 빌드 때 채널 주소 목록을 만든다. */
export function generateStaticParams() {
  return listChannelIds().map((id) => ({ id }));
}

/** 채널 상세 페이지. 수락 전 · 뒤 모드는 공개 스위치와 자료 키로 정한다. */
export default async function ChannelPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const site = getSite();
  const channel = getChannel(id);
  return <ChannelView site={site} channel={channel} />;
}
