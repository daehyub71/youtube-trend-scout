// 빌드 때 서버에서만 읽는 공개 자료 로더. web/data/ (prepare 가 채운다)를 기본으로 본다.
// 모든 함수는 root 를 받을 수 있어 테스트가 web/fixtures/ 를 직접 가리킬 수 있다.
import { existsSync, readFileSync, readdirSync } from "node:fs";
import path from "node:path";

import type { ChannelFile, EpisodeFile, MonthlyIndex, MonthlyIndexEntry, MonthlyIssue, SiteIndex, TopicFile } from "./types";

/** 기본 자료 폴더: 실행 위치(web/)의 data/. */
export function defaultDataDir(): string {
  return path.join(process.cwd(), "data");
}

/** JSON 한 개를 읽는다. 없으면 어떻게 고치는지 알려 주며 던진다. */
function readJson<T>(file: string): T {
  if (!existsSync(file)) {
    throw new Error(`자료 파일이 없습니다: ${file} — npm run prepare-data 를 먼저 실행하세요`);
  }
  return JSON.parse(readFileSync(file, "utf8")) as T;
}

/** 폴더 안 .json 파일 이름(확장자 없이). 폴더가 없으면 빈 목록. */
function jsonKeys(dir: string): string[] {
  if (!existsSync(dir)) return [];
  return readdirSync(dir)
    .filter((name) => name.endsWith(".json"))
    .map((name) => name.slice(0, -".json".length))
    .sort();
}

/** 사이트 색인(site.json). 없으면 던진다. */
export function getSite(root: string = defaultDataDir()): SiteIndex {
  return readJson<SiteIndex>(path.join(root, "site.json"));
}

/** 주제 자료(topics/<key>.json). 없으면 던진다. */
export function getTopic(key: string, root: string = defaultDataDir()): TopicFile {
  return readJson<TopicFile>(path.join(root, "topics", `${key}.json`));
}

/** TOP10 편 자료(episodes/<key>.json). 없으면 던진다. */
export function getEpisode(key: string, root: string = defaultDataDir()): EpisodeFile {
  return readJson<EpisodeFile>(path.join(root, "episodes", `${key}.json`));
}

/** 채널 자료(channels/<id>.json). 없으면 던진다. */
export function getChannel(id: string, root: string = defaultDataDir()): ChannelFile {
  return readJson<ChannelFile>(path.join(root, "channels", `${id}.json`));
}

/** 활성 주제 중 자료 파일이 있는 주제 key 목록. */
export function listTopicKeys(root: string = defaultDataDir()): string[] {
  const site = getSite(root);
  const files = new Set(jsonKeys(path.join(root, "topics")));
  return site.topics
    .filter((t) => t.status === "active" && files.has(t.key))
    .map((t) => t.key);
}

/** 자료 파일이 있는 편 key 목록(site.json 의 편 순서). */
export function listEpisodeKeys(root: string = defaultDataDir()): string[] {
  const site = getSite(root);
  const files = new Set(jsonKeys(path.join(root, "episodes")));
  return site.episodes.map((e) => e.key).filter((key) => files.has(key));
}

/** 채널 id 목록(channels/ 파일 이름). */
export function listChannelIds(root: string = defaultDataDir()): string[] {
  return jsonKeys(path.join(root, "channels"));
}

/** 월간호 색인(reports/index.json). 파일이 없으면 빈 목록(첫 월간호 전). */
export function getReportIndex(root: string = defaultDataDir()): MonthlyIndex {
  const file = path.join(root, "reports", "index.json");
  if (!existsSync(file)) return { issues: [] };
  return readJson<MonthlyIndex>(file);
}

/** 월간호 한 호(reports/<YYYY-MM>/<topic>.json). 없으면 던진다. */
export function getIssue(month: string, topic: string, root: string = defaultDataDir()): MonthlyIssue {
  return readJson<MonthlyIssue>(path.join(root, "reports", month, `${topic}.json`));
}

/** 자료 파일이 있는 월간호 색인 항목(색인 순서, 최신 달이 앞). */
export function listReportIssues(root: string = defaultDataDir()): MonthlyIndexEntry[] {
  return getReportIndex(root).issues.filter((entry) =>
    existsSync(path.join(root, "reports", entry.month, `${entry.topic}.json`)),
  );
}

/** 최신 달의 월간호 항목들(홈 「최신 월간호」). 없으면 빈 목록. */
export function latestReportIssues(root: string = defaultDataDir()): MonthlyIndexEntry[] {
  const all = listReportIssues(root);
  if (all.length === 0) return [];
  return all.filter((entry) => entry.month === all[0].month);
}
