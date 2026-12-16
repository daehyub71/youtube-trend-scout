// 주제 화면의 조건 필터: 주소 쿼리 ↔ 조건 ↔ 채널 목록. 순수 함수만 둔다.
import type { ChannelSummary } from "./types";

export type SubsBucket = "lt1" | "1to10" | "gte10";

/** 주제 화면 조건. 값이 없으면 걸리지 않는다. */
export interface Conditions {
  subs?: SubsBucket;
  fresh?: boolean;
  longForm?: boolean;
  gender?: string;
  age?: string;
  group?: string;
  rising?: boolean;
}

/** 쿼리 키 ↔ 조건 키. 주소에 남는 이름이다. */
const SUBS_VALUES: readonly SubsBucket[] = ["lt1", "1to10", "gte10"];
const MAN = 10_000;
const FRESH_DAYS = 365;
const DAY_MS = 24 * 60 * 60 * 1000;
const LONG_RATIO = 0.7;

/** 값 읽기용 최소 인터페이스(URLSearchParams 또는 Next 의 searchParams 객체). */
type ParamSource = URLSearchParams | Record<string, string | string[] | undefined>;

function readParam(source: ParamSource, key: string): string | undefined {
  if (source instanceof URLSearchParams) {
    return source.get(key) ?? undefined;
  }
  const raw = source[key];
  return Array.isArray(raw) ? raw[0] : raw;
}

/** 주소 쿼리를 조건으로 읽는다. 모르는 값은 버린다. */
export function parseConditions(source: ParamSource): Conditions {
  const out: Conditions = {};
  const subs = readParam(source, "subs");
  if (subs && (SUBS_VALUES as readonly string[]).includes(subs)) out.subs = subs as SubsBucket;
  if (readParam(source, "fresh") === "1") out.fresh = true;
  if (readParam(source, "long") === "1") out.longForm = true;
  const gender = readParam(source, "gender");
  if (gender) out.gender = gender;
  const age = readParam(source, "age");
  if (age) out.age = age;
  const group = readParam(source, "group");
  if (group) out.group = group;
  if (readParam(source, "rising") === "1") out.rising = true;
  return out;
}

/** 조건을 쿼리 문자열(앞의 ? 없이)로 쓴다. 순서는 항상 같다. */
export function toQuery(conditions: Conditions): string {
  const params = new URLSearchParams();
  if (conditions.subs) params.set("subs", conditions.subs);
  if (conditions.fresh) params.set("fresh", "1");
  if (conditions.longForm) params.set("long", "1");
  if (conditions.gender) params.set("gender", conditions.gender);
  if (conditions.age) params.set("age", conditions.age);
  if (conditions.group) params.set("group", conditions.group);
  if (conditions.rising) params.set("rising", "1");
  return params.toString();
}

/** 구독자 수가 어느 버킷에 드는지. null 이면 어디에도 안 든다. */
function bucketOf(subscribers: number | null): SubsBucket | null {
  if (subscribers === null) return null;
  if (subscribers < MAN) return "lt1";
  if (subscribers < 10 * MAN) return "1to10";
  return "gte10";
}

/** 첫 영상이 기준일 365일 안인지(기준일 이후 첫 영상은 제외). */
function isFresh(firstVideoAt: string | null, asof: string): boolean {
  if (!firstVideoAt) return false;
  const gap = Date.parse(asof) - Date.parse(firstVideoAt);
  return gap >= 0 && gap <= FRESH_DAYS * DAY_MS;
}

/** 일반 영상 비율이 70% 이상인지. 영상이 없으면 아니다. */
function isLongForm(channel: ChannelSummary): boolean {
  const total = channel.long_count + channel.short_count;
  if (total === 0) return false;
  return channel.long_count / total >= LONG_RATIO;
}

/**
 * 조건을 모두 만족하는 채널만 남긴다(새 배열).
 *
 * @param channels 채널 요약 목록.
 * @param conditions 주제 화면 조건.
 * @param asof 기준 시각(ISO). fresh 계산에 쓴다.
 * @param rankingPublic 수락 뒤 여부. rising 은 M7 전까지 어떤 모드에서도 거르지 않는다.
 * @returns 조건을 통과한 채널.
 */
export function applyConditions(
  channels: ChannelSummary[],
  conditions: Conditions,
  asof: string,
  rankingPublic: boolean,
): ChannelSummary[] {
  // rankingPublic 은 rising 처리에만 쓰인다. 증가량은 M7에서 들어온다.
  void rankingPublic;
  return channels.filter((channel) => {
    if (conditions.subs && bucketOf(channel.subscribers) !== conditions.subs) return false;
    if (conditions.fresh && !isFresh(channel.first_video_at, asof)) return false;
    if (conditions.longForm && !isLongForm(channel)) return false;
    const attrs: Array<[string | undefined, string]> = [
      [conditions.gender, "gender"],
      [conditions.age, "age"],
      [conditions.group, "group"],
    ];
    for (const [value, attr] of attrs) {
      if (value && !channel.attributes.some((a) => a.attr === attr && a.value === value)) return false;
    }
    return true;
  });
}

/**
 * 채널을 정렬한 새 배열을 준다. 수락 전은 제목 가나다순, 수락 뒤는 최근 10편 총 조회수 내림차순(없으면 순위).
 *
 * @param channels 채널 요약 목록.
 * @param rankingPublic 수락 뒤 여부.
 * @returns 정렬된 복사본. 순위가 없는 채널은 맨 뒤.
 */
export function sortChannels(channels: ChannelSummary[], rankingPublic: boolean): ChannelSummary[] {
  const copy = [...channels];
  if (!rankingPublic) {
    return copy.sort((a, b) => a.title.localeCompare(b.title, "ko"));
  }
  // 총 조회수가 없는 채널은 맨 뒤, 총 조회수가 같으면 순위 오름차순
  const totalOf = (c: ChannelSummary): number => c.total_views_recent ?? -1;
  const rankOf = (c: ChannelSummary): number => c.rank ?? Number.MAX_SAFE_INTEGER;
  return copy.sort((a, b) => totalOf(b) - totalOf(a) || rankOf(a) - rankOf(b));
}

/** 칩 묶음에 보일 값들. 데이터에 있는 것만 나온다. */
export interface AvailableChips {
  subs: SubsBucket[];
  fresh: boolean;
  longForm: boolean;
  gender: Array<{ value: string; label: string }>;
  age: Array<{ value: string; label: string }>;
  group: Array<{ value: string; label: string }>;
  rising: boolean;
}

/**
 * 주제 목록에서 보일 칩을 고른다.
 *
 * @param channels 채널 요약 목록.
 * @param rankingPublic 수락 뒤 여부. 수락 전에는 rising 칩을 숨긴다.
 * @returns 칩 묶음별 보일 항목.
 */
export function availableChips(channels: ChannelSummary[], rankingPublic: boolean): AvailableChips {
  const subs = SUBS_VALUES.filter((bucket) => channels.some((c) => bucketOf(c.subscribers) === bucket));
  const valuesOf = (attr: string) => {
    const seen = new Map<string, string>();
    for (const channel of channels) {
      for (const tag of channel.attributes) {
        if (tag.attr === attr && !seen.has(tag.value)) seen.set(tag.value, tag.label);
      }
    }
    return [...seen].map(([value, label]) => ({ value, label }));
  };
  return {
    subs,
    fresh: channels.some((c) => c.first_video_at !== null),
    longForm: channels.some((c) => c.long_count + c.short_count > 0),
    gender: valuesOf("gender"),
    age: valuesOf("age"),
    group: valuesOf("group"),
    rising: rankingPublic,
  };
}
