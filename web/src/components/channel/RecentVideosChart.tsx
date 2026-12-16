"use client";

import { BarController, BarElement, CategoryScale, Chart, LinearScale, Tooltip } from "chart.js";
import { useEffect, useRef } from "react";

import { TableToggle } from "@/components/channel/TableToggle";
import { RecentVideosTable } from "@/components/channel/ChartTables";
import { axisNumber, videoBars } from "@/components/channel/chartData";
import type { VideoWithViews } from "@/lib/types";

Chart.register(BarController, BarElement, CategoryScale, LinearScale, Tooltip);

/**
 * 최근 영상 조회수 막대 그래프. 막대 색: 터진 영상 자홍 · 쇼츠 라벤더 · 나머지 분홍.
 *
 * @param props.recent 최근 영상 목록.
 * @param props.popular 인기 영상 목록(앞 3편이 터진 영상).
 */
export function RecentVideosChart({ recent, popular }: { recent: VideoWithViews[]; popular: VideoWithViews[] }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const bars = videoBars(recent, popular);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const chart = new Chart(canvas, {
      type: "bar",
      data: {
        labels: bars.map((b) => b.date.slice(5)),
        datasets: [
          {
            label: "조회수",
            data: bars.map((b) => b.views),
            backgroundColor: bars.map((b) => b.color),
            borderRadius: 4,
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
  }, [JSON.stringify(bars)]);

  return (
    <div className="flex flex-col gap-3">
      <div className="relative h-[240px] w-full">
        <canvas ref={canvasRef} aria-hidden="true" />
      </div>
      <TableToggle table={<RecentVideosTable bars={bars} />} />
    </div>
  );
}
