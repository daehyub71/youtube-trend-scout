import { Thumb } from "@/components/Thumb";
import type { ReportVideoRef } from "@/lib/types";

/**
 * 리포트 영상 카드: 미리보기 · 제목 · 채널 · 한 줄 요약 · 유튜브 링크. 숫자는 없다.
 *
 * @param props.video 영상 자료.
 */
export function ReportVideoCard({ video }: { video: ReportVideoRef }) {
  return (
    <article className="flex flex-col gap-2.5 rounded-2xl border border-line bg-surface p-4">
      <a href={video.url} target="_blank" rel="noopener noreferrer" className="block">
        <Thumb videoId={video.video_id} title={video.title} />
      </a>
      <div className="flex flex-col gap-1">
        <a href={video.url} target="_blank" rel="noopener noreferrer" className="text-[15px] font-bold leading-snug text-ink hover:text-accent">
          {video.title}
        </a>
        <span className="text-xs text-muted">{video.channel_title}</span>
        {video.summary ? <p className="text-sm leading-relaxed text-muted">{video.summary}</p> : null}
      </div>
    </article>
  );
}
