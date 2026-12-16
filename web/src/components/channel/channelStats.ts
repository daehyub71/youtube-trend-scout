// 채널 상세 숫자 칸 도우미(순수 함수). 증가량 · 성장 값은 만들지 않는다(D25).
import { formatDate } from "@/lib/format";
import type { ChannelFile, ChannelSummary } from "@/lib/types";

/** 4번째 칸: 수락 전은 최근 업로드, 수락 뒤는 업로드 주기. */
export interface FourthStat {
  label: string;
  value: string;
}

/**
 * 채널 모드: 수락 뒤(ranked)는 업로드 주기 값이 자료에 있을 때만 켠다.
 *
 * @param rankingPublic 사이트 공개 스위치.
 * @param channel 채널 자료.
 * @returns 수락 뒤 여부.
 */
export function isRankedChannel(rankingPublic: boolean, channel: Pick<ChannelSummary, "upload_interval_days">): boolean {
  return rankingPublic && channel.upload_interval_days !== undefined;
}

/**
 * 업로드 주기 표기: 3.5 → 「약 3.5일마다」, 2 → 「약 2일마다」.
 *
 * @param days 업로드 주기(일).
 * @returns 표기 문자열.
 */
export function uploadIntervalText(days: number): string {
  const rounded = Math.round(days * 10) / 10;
  return `약 ${Number.isInteger(rounded) ? rounded : rounded.toFixed(1)}일마다`;
}

/**
 * 4번째 칸 내용. 수락 전에는 업로드 주기 키를 읽지 않는다.
 *
 * @param channel 채널 자료.
 * @param ranked 수락 뒤 여부.
 * @returns 칸 이름과 값.
 */
export function fourthStat(channel: ChannelSummary, ranked: boolean): FourthStat {
  if (ranked && channel.upload_interval_days !== undefined) {
    return { label: "업로드 주기", value: uploadIntervalText(channel.upload_interval_days) };
  }
  return {
    label: "최근 업로드",
    value: channel.last_upload_at ? formatDate(channel.last_upload_at) : "—",
  };
}

/**
 * 긴 영상 비율이 70% 이상이면 「긴 영상 중심」.
 *
 * @param channel 일반 · 쇼츠 편수를 가진 채널.
 * @returns 긴 영상 중심 여부.
 */
export function isLongFocused(channel: Pick<ChannelFile, "long_count" | "short_count">): boolean {
  const total = channel.long_count + channel.short_count;
  return total > 0 && channel.long_count / total >= 0.7;
}
