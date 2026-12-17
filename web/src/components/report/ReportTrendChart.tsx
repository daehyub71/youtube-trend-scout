"use client";

import { Chart, Filler, LinearScale, CategoryScale, LineController, LineElement, PointElement, Tooltip } from "chart.js";
import { useEffect, useRef } from "react";

import { LINE_COLOR, axisNumber } from "@/components/channel/chartData";
import type { ReportNaverSignal } from "@/lib/types";

Chart.register(LineController, LineElement, PointElement, CategoryScale, LinearScale, Filler, Tooltip);

/**
 * 네이버 검색어 트렌드 선 그래프(채널 구독자 그래프와 같은 Chart.js 방식). 점이 2개 미만이면 쓰지 않는다.
 *
 * @param props.signal 네이버 추이 자료.
 */
export function ReportTrendChart({ signal }: { signal: ReportNaverSignal }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const labels = signal.points.map(([date]) => date);
  const values = signal.points.map(([, value]) => value);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || values.length < 2) return;
    const chart = new Chart(canvas, {
      type: "line",
      data: {
        labels,
        datasets: [
          {
            label: signal.keyword,
            data: values,
            borderColor: LINE_COLOR,
            backgroundColor: "rgba(46, 107, 119, 0.12)",
            fill: true,
            tension: 0.3,
            pointRadius: 2,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: {
          y: { ticks: { precision: 0, callback: (value) => axisNumber(Number(value)) } },
        },
      },
    });
    return () => chart.destroy();
    // 자료가 바뀔 때만 다시 그린다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [JSON.stringify(signal.points)]);

  return (
    <div className="relative h-[220px] w-full">
      <canvas ref={canvasRef} role="img" aria-label={`${signal.keyword} 검색어 추이`} />
    </div>
  );
}
