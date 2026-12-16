// 가짜 자료(web/fixtures/) 생성기. 같은 입력이면 항상 같은 파일을 쓴다(결정적).
// 실제 채널 이름 · id · 영상 id 는 한 글자도 넣지 않는다 — 공개 저장소이기 때문이다.
// 주제 목록은 저장소 config/topic_catalog.json 을 그대로 읽는다.
import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";

const WEB_ROOT = path.resolve(__dirname, "..");
const FIXTURE_DIR = path.join(WEB_ROOT, "fixtures");
const CATALOG = path.resolve(WEB_ROOT, "..", "config", "topic_catalog.json");
const SCHEMA = "site/1";
const ASOF = "2026-12-15T06:30:00+09:00";
const SYLLABLES = ["가", "나", "다", "라", "마", "바", "사", "아", "자", "차", "카", "타"];
const SUBS = [4200, 8800, 15300, 23100, 46000, 98000, 120000, 240000, 510000, 1300000, 3400000, 780000];

interface Catalog {
  fields: Array<{ key: string; label: string }>;
  topics: Array<{ key: string; label: string; field: string; bg: string; status: string }>;
}

/** 채널 요약(ChannelSummary 모양만). 수락 뒤 칸은 넣지 않는다. */
function summary(i: number): Record<string, unknown> {
  const idx = i + 1;
  const channelId = `UCfakeChannel${String(idx).padStart(11, "0")}`;
  const fresh = idx % 3 === 2;
  const subs = SUBS[i];
  const attributes: Record<string, string>[] = [
    {
      attr: "gender",
      value: "female",
      label: "여성",
      evidence: "채널 소개 「혼자 오르는 여자의 산 기록」",
    },
    idx % 2 === 0
      ? { attr: "age", value: "30s", label: "30대", evidence: "채널 소개 「서른 번째 겨울 산행」" }
      : { attr: "age", value: "40s", label: "40대", evidence: "채널 소개 「마흔에 시작한 등산」" },
  ];
  if (idx % 3 === 0) {
    attributes.push({ attr: "group", value: "solo", label: "혼자", evidence: "채널 소개 「혼자 떠나는 산」" });
  }
  return {
    channel_id: channelId,
    title: `예시 채널 ${SYLLABLES[i]}`,
    handle: `@fakehiker${String(idx).padStart(2, "0")}`,
    url: `https://www.youtube.com/channel/${channelId}`,
    avatar_url: null,
    blurb: "혼자 오르는 여자의 산 기록을 올립니다.",
    subscribers: subs,
    total_views: subs * (40 + idx * 7),
    long_count: 40 + ((idx * 3) % 25),
    short_count: (idx * 5) % 18,
    first_video_at: fresh ? `2026-0${(idx % 9) + 1}-02T09:00:00+09:00` : `${2016 + (idx % 8)}-04-15T09:00:00+09:00`,
    last_upload_at: `2026-12-${String(10 + (idx % 5)).padStart(2, "0")}T20:00:00+09:00`,
    latest_video: { video_id: videoId(i, 0), title: `예시 영상 ${idx}-1`, published_at: `2026-12-${10 + (idx % 5)}T20:00:00+09:00` },
    attributes,
  };
}

/** 영상 id: fakeVid + 4자리 (채널 번호 × 20 + 순번). */
function videoId(channelIndex: number, k: number): string {
  return `fakeVid${String(channelIndex * 20 + k + 1).padStart(4, "0")}`;
}

/** 추이 날짜: 2026-11-16 부터 30일(d = 0..29). */
function seriesDate(d: number): string {
  const day = 16 + d;
  return day <= 30 ? `2026-11-${String(day).padStart(2, "0")}` : `2026-12-${String(day - 30).padStart(2, "0")}`;
}

/** 채널 상세 파일(요약 + 상세 칸). */
function channelFile(i: number): Record<string, unknown> {
  const base = summary(i);
  const idx = i + 1;
  const recent = Array.from({ length: 20 }, (_, k) => ({
    video_id: videoId(i, k),
    title: `예시 영상 ${idx}-${k + 1}`,
    published_at: `2026-12-${String(15 - (k % 14)).padStart(2, "0")}T20:00:00+09:00`,
    views: 1000 + ((idx * 977 + k * 1543) % 40000),
    is_short: k % 5 === 4,
  }));
  const popular = [...recent].sort((a, b) => b.views - a.views).slice(0, 3);
  const series = Array.from({ length: 30 }, (_, d) => ({
    date: seriesDate(d),
    subscribers: (base.subscribers as number) - (29 - d) * 3,
    total_views: (base.total_views as number) - (29 - d) * 900,
  }));
  return {
    schema: SCHEMA,
    ...base,
    description: "예시 채널 소개입니다. 실제 채널이 아닙니다.",
    topics: ["hiking"],
    episodes: i < 10 ? [episodeRef(i)] : [],
    series,
    recent_videos: recent,
    popular_videos: popular,
  };
}

/** 속한 편 줄. 첫 채널만 가짜 소개 글을 붙인다(채널 화면의 편 소개 글 표시 확인용). */
function episodeRef(i: number): { key: string; title: string; intro?: string } {
  const base = { key: "hiking-longform", title: "요즘 뜨는 등산 유튜버 TOP10" };
  if (i !== 0) return base;
  return {
    ...base,
    intro:
      "예시 채널의 가짜 소개 문장입니다. 혼자 산을 오르며 남긴 짧은 기록을 차분하게 올립니다. 처음 걷는 사람도 따라 할 수 있는 코스를 골라 소개합니다. 실제 채널이 아닙니다.",
  };
}

async function writeJson(file: string, data: unknown): Promise<void> {
  await mkdir(path.dirname(file), { recursive: true });
  await writeFile(file, `${JSON.stringify(data, null, 2)}\n`, "utf8");
}

async function main(): Promise<void> {
  const catalog = JSON.parse(await readFile(CATALOG, "utf8")) as Catalog;
  const topics = catalog.topics.map((t) => ({
    key: t.key,
    label: t.label,
    field: t.field,
    bg: t.bg,
    status: t.status,
    channel_count: t.key === "hiking" ? 12 : 0,
    asof: t.key === "hiking" ? ASOF : null,
  }));
  const episodes = [
    {
      key: "hiking-longform",
      title: "요즘 뜨는 등산 유튜버 TOP10",
      topic: "hiking",
      asof: ASOF,
      channel_count: 10,
    },
  ];
  await writeJson(path.join(FIXTURE_DIR, "site.json"), {
    schema: SCHEMA,
    generated_at: ASOF,
    asof: ASOF,
    ranking_public: false,
    fields: catalog.fields,
    topics,
    episodes,
  });

  const summaries = Array.from({ length: 12 }, (_, i) => summary(i));
  await writeJson(path.join(FIXTURE_DIR, "topics", "hiking.json"), {
    schema: SCHEMA,
    key: "hiking",
    label: "등산",
    field: "outdoor",
    bg: "/topic-bg/hiking.jpg",
    asof: ASOF,
    channels: summaries,
  });
  await writeJson(path.join(FIXTURE_DIR, "episodes", "hiking-longform.json"), {
    schema: SCHEMA,
    key: "hiking-longform",
    title: "요즘 뜨는 등산 유튜버 TOP10",
    topic: "hiking",
    asof: ASOF,
    criteria: {
      metric: "최근 일반 영상 10편 총 조회수",
      exclude: "쇼츠 위주 채널 · 광고성 채널",
      target: "올해 올린 긴 영상 중 등산 영상 10편 이상 · 최근 90일 안에 일반 영상 공개",
    },
    channels: summaries.slice(0, 10),
    reserve: summaries.slice(10),
  });
  for (let i = 0; i < 12; i++) {
    const file = channelFile(i);
    await writeJson(path.join(FIXTURE_DIR, "channels", `${file.channel_id as string}.json`), file);
  }
  console.log(`가짜 자료 생성: ${FIXTURE_DIR}`);
}

main().catch((err: unknown) => {
  console.error(err);
  process.exit(1);
});
