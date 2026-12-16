import { formatNumber } from "@/lib/format";
import { KIND_LABEL, type SubscriberPoints, type VideoBar } from "@/components/channel/chartData";

/**
 * 구독자 추이 표(그래프와 같은 숫자).
 *
 * @param props.points 날짜 오름차순 자료.
 */
export function SubscriberTable({ points }: { points: SubscriberPoints }) {
  return (
    <table className="w-full text-left text-sm">
      <caption className="sr-only">구독자 추이 표</caption>
      <thead>
        <tr className="border-b border-line text-muted">
          <th scope="col" className="py-1.5 font-bold">날짜</th>
          <th scope="col" className="py-1.5 text-right font-bold">구독자</th>
        </tr>
      </thead>
      <tbody>
        {points.labels.map((label, i) => (
          <tr key={label} className="border-b border-line">
            <td className="tnum py-1.5">{label}</td>
            <td className="tnum py-1.5 text-right">
              {points.values[i] === null ? "기록 없음" : formatNumber(points.values[i] as number)}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/**
 * 최근 영상 조회수 표(그래프와 같은 숫자). 공개일 오름차순.
 *
 * @param props.bars 막대 목록.
 */
export function RecentVideosTable({ bars }: { bars: VideoBar[] }) {
  return (
    <table className="w-full text-left text-sm">
      <caption className="sr-only">최근 영상 조회수 표</caption>
      <thead>
        <tr className="border-b border-line text-muted">
          <th scope="col" className="py-1.5 font-bold">공개일</th>
          <th scope="col" className="py-1.5 font-bold">제목</th>
          <th scope="col" className="py-1.5 font-bold">구분</th>
          <th scope="col" className="py-1.5 text-right font-bold">조회수</th>
        </tr>
      </thead>
      <tbody>
        {bars.map((bar) => (
          <tr key={bar.videoId} className="border-b border-line">
            <td className="tnum py-1.5">{bar.date}</td>
            <td className="py-1.5">{bar.title}</td>
            <td className="py-1.5">{KIND_LABEL[bar.kind]}</td>
            <td className="tnum py-1.5 text-right">{formatNumber(bar.views)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
