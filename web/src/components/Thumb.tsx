import { thumbUrl } from "@/lib/thumb";

/**
 * 영상 미리보기 그림(유튜브 서버에서 지연 로드, 16:9).
 *
 * @param props.videoId 영상 id.
 * @param props.title 영상 제목(대체 글).
 */
export function Thumb({ videoId, title, className = "" }: { videoId: string; title: string; className?: string }) {
  return (
    // eslint-disable-next-line @next/next/no-img-element -- 정적 내보내기 + 외부 그림이라 next/image 를 쓰지 않는다
    <img
      src={thumbUrl(videoId)}
      alt={title}
      loading="lazy"
      width={320}
      height={180}
      className={`aspect-video w-full rounded-lg bg-pink-soft object-cover ${className}`}
    />
  );
}
