import type { ClosePair } from "@/components/episode/episodeModel";

/**
 * 접전 띠(청록). 순위 차이가 5% 안인 짝을 알린다.
 *
 * @param props.pairs 접전 짝 목록(없으면 그리지 않는다).
 */
export function CloseCallStrip({ pairs }: { pairs: ClosePair[] }) {
  if (pairs.length === 0) return null;
  return (
    <div role="note" className="flex flex-col gap-2 rounded-xl bg-teal-soft px-5 py-4 text-sm text-ink">
      {pairs.map((pair) => (
        <p key={`${pair.upper.channel_id}-${pair.lower.channel_id}`}>
          <span className="font-bold text-teal">접전</span>{" "}
          {pair.upper.rank}위와 {pair.lower.rank}위는 차이가 5% 안입니다. 집계 시각에 따라 바뀔 수 있습니다.
        </p>
      ))}
    </div>
  );
}
