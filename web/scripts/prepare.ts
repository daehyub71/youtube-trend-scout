// 빌드 전 자료 준비: SITE_DATA_DIR(없으면 ~/.cache/youtube-trend-scout/site) 의 자료 전체를 web/data/ 로 복사한다.
// SITE_DATA=fixture 이거나 원천에 site.json 이 없으면 web/fixtures/ 를 쓴다. 복사본은 git 에 올리지 않는다.
import { cp, mkdir, readdir, readFile, rm, stat } from "node:fs/promises";
import { homedir } from "node:os";
import path from "node:path";

import { findBadValues } from "../src/lib/validate";

const WEB_ROOT = path.resolve(__dirname, "..");
const FIXTURE_DIR = path.join(WEB_ROOT, "fixtures");
const OUT_DIR = path.join(WEB_ROOT, "data");

/** 파일이 있는지. */
async function exists(file: string): Promise<boolean> {
  try {
    await stat(file);
    return true;
  } catch {
    return false;
  }
}

/** 원천 폴더를 고른다. */
async function chooseSource(): Promise<string> {
  if (process.env.SITE_DATA === "fixture") return FIXTURE_DIR;
  const real = process.env.SITE_DATA_DIR ?? path.join(homedir(), ".cache", "youtube-trend-scout", "site");
  if (await exists(path.join(real, "site.json"))) return real;
  return FIXTURE_DIR;
}

/** 검사할 JSON 파일 목록(site.json · topics · episodes · channels 의 .json). */
async function jsonFiles(source: string): Promise<string[]> {
  const files = [path.join(source, "site.json")];
  for (const dir of ["topics", "episodes", "channels"]) {
    const dirPath = path.join(source, dir);
    if (!(await exists(dirPath))) continue;
    for (const name of await readdir(dirPath)) {
      if (name.endsWith(".json")) files.push(path.join(dirPath, name));
    }
  }
  return files;
}

/** 원천 폴더 전체를 web/data/ 로 옮긴다(기존 복사본은 먼저 지운다). 허용 목록에 없는 값이 있으면 아무것도 복사하지 않는다. */
async function main(): Promise<void> {
  const source = await chooseSource();
  if (!(await exists(path.join(source, "site.json")))) {
    throw new Error(`site.json 이 없습니다: ${source}`);
  }

  const problems: string[] = [];
  for (const file of await jsonFiles(source)) {
    const data: unknown = JSON.parse(await readFile(file, "utf8"));
    problems.push(...findBadValues(data, path.relative(source, file)));
  }
  if (problems.length > 0) {
    for (const problem of problems) console.error(problem);
    console.error(`prepare-data 실패: 허용 목록에 맞지 않는 값 ${problems.length}건 (복사하지 않음)`);
    process.exit(1);
  }

  await rm(OUT_DIR, { recursive: true, force: true });
  await mkdir(OUT_DIR, { recursive: true });
  for (const entry of await readdir(source)) {
    await cp(path.join(source, entry), path.join(OUT_DIR, entry), { recursive: true });
  }
  console.log(`자료 준비: ${source} → web/data/`);
}

main().catch((err: unknown) => {
  const msg = err instanceof Error ? err.message : String(err);
  console.error(`prepare-data 실패: ${msg}`);
  process.exit(1);
});
