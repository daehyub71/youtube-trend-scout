"use client";

import { Chart, Filler, LinearScale, CategoryScale, LineController, LineElement, PointElement, Tooltip } from "chart.js";
import { useEffect, useRef } from "react";

import { TableToggle } from "@/components/channel/TableToggle";
import { LINE_COLOR, seriesReadiness, subscriberPoints, axisNumber } from "@/components/channel/chartData";
import { SubscriberTable } from "@/components/channel/ChartTables";
import type { SeriesPoint } from "@/lib/types";

Chart.register(LineController, LineElement, PointElement, CategoryScale, LinearScale, Filler, Tooltip);

/**
 * 구독자 추이 선 그래프. 숫자가 2일치보다 적으면 그래프 대신 안내를 쓴다.
 *
 * @param props.series 30일 추이 자료.
 */
export function SubscriberChart({ series }: { series: SeriesPoint[] }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const readiness = seriesReadiness(series);
  const points = subscriberPoints(series);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !readiness.ready) return;
    const chart = new Chart(canvas, {
      type: "line",
      data: {
        labels: points.labels,
        datasets: [
          {
            label: "구독자",
            data: points.values,
            borderColor: LINE_COLOR,
            backgroundColor: "rgba(46, 107, 119, 0.12)",
            fill: true,
            tension: 0.3,
            spanGaps: true,
            pointRadius: 2,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: {
          y: { ticks: { callback: (value) => axisNumber(Number(value)) } },
        },
      },
    });
    return () => chart.destroy();
    // 자료가 바뀔 때만 다시 그린다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [readiness.ready, JSON.stringify(series)]);

  if (!readiness.ready) {
    return <p className="text-sm text-muted">매일 숫자가 쌓이는 중입니다 ({readiness.n}일치)</p>;
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="relative h-[220px] w-full">
        <canvas ref={canvasRef} aria-hidden="true" />
      </div>
      <TableToggle table={<SubscriberTable points={points} />} />
    </div>
  );
}
