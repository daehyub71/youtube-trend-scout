// 월간호 화면 도우미(순수 함수). 빈 조각(null · 빈 목록)을 어떻게 그릴지 정한다.
import { formatDate } from "@/lib/format";
import type { MonthlyIssue, ReportNaverSignal } from "@/lib/types";

/** 「2027-01-01 ~ 2027-01-31」 형식의 기간 글. */
export function periodText(issue: Pick<MonthlyIssue, "period">): string {
  return `${formatDate(issue.period.start)} ~ ${formatDate(issue.period.end)}`;
}

/** 「2027년 1월」 형식의 달 글(2027-01 → 2027년 1월). */
export function monthText(month: string): string {
  const [year, mm] = month.split("-");
  return `${year}년 ${Number(mm)}월`;
}

/** 유튜브 밖 신호 구역을 그릴 내용이 있는지(네이버 추이 또는 기사). */
export function hasOutsideSignals(signals: MonthlyIssue["signals"]): boolean {
  return Boolean(signals.naver) || signals.news.length > 0;
}

/** 네이버 추이 선을 그릴 수 있는지: 점이 2개 이상. */
export function naverReady(naver: ReportNaverSignal | null): boolean {
  return (naver?.points.length ?? 0) >= 2;
}
