import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { RANKING_ONLY_KEYS } from "./types";

// 공개 저장소의 가짜 자료를 지킨다: 수락 뒤 키가 없고, 채널 id 는 전부 가짜다.
const FIXTURES = path.resolve(process.cwd(), "fixtures");

/** 폴더 안 모든 파일 경로(재귀). */
function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const full = path.join(dir, name);
    return statSync(full).isDirectory() ? walk(full) : [full];
  });
}

/** JSON 값 안의 모든 키 이름을 모은다. */
function collectKeys(value: unknown, out: string[]): string[] {
  if (Array.isArray(value)) {
    value.forEach((item) => collectKeys(item, out));
  } else if (value && typeof value === "object") {
    for (const [key, inner] of Object.entries(value)) {
      out.push(key);
      collectKeys(inner, out);
    }
  }
  return out;
}

/** JSON 값 안에서 특정 키의 문자열 값을 모은다. */
function collectStringsAt(value: unknown, key: string, out: string[]): string[] {
  if (Array.isArray(value)) {
    value.forEach((item) => collectStringsAt(item, key, out));
  } else if (value && typeof value === "object") {
    for (const [k, inner] of Object.entries(value)) {
      if (k === key && typeof inner === "string") out.push(inner);
      collectStringsAt(inner, key, out);
    }
  }
  return out;
}

describe("가짜 자료 안전 검사", () => {
  const files = walk(FIXTURES).filter((f) => f.endsWith(".json"));

  it("fixtures 에 수락 뒤 전용 키가 없다", () => {
    const hits: string[] = [];
    for (const file of files) {
      const keys = collectKeys(JSON.parse(readFileSync(file, "utf8")), []);
      for (const key of keys) {
        if ((RANKING_ONLY_KEYS as readonly string[]).includes(key)) hits.push(`${path.basename(file)}:${key}`);
      }
    }
    expect(hits).toEqual([]);
  });

  it("채널 id 는 전부 UCfake 로 시작한다(파일 이름 · 값)", () => {
    const channelFiles = files.filter((f) => f.includes(`${path.sep}channels${path.sep}`));
    expect(channelFiles.length).toBeGreaterThan(0);
    for (const file of channelFiles) {
      expect(path.basename(file)).toMatch(/^UCfake/);
    }
    for (const file of files) {
      const ids = collectStringsAt(JSON.parse(readFileSync(file, "utf8")), "channel_id", []);
      for (const id of ids) {
        expect(id.startsWith("UCfake"), `${path.basename(file)}: ${id}`).toBe(true);
      }
    }
  });
});
