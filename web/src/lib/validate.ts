// 자료 허용 목록 검사: 빌드 전에 사이트 JSON 의 ID·주소가 정해진 모양인지 확인한다.
// 문제 문자열에는 경로와 키 이름만 넣고 값은 넣지 않는다(잘못된 값이 로그에 남지 않도록).

const CHANNEL_ID = /^UC[A-Za-z0-9_-]{22}$/;
const VIDEO_ID = /^[A-Za-z0-9_-]{11}$/;
const BG = /^\/topic-bg\/[a-z0-9-]+\.jpg$/;
// 실제 자료에 쓰이는 형식은 채널 주소뿐이다(fixtures · 실데이터 확인). 영상 주소 형식은 쓰이면 그때 추가한다.
const CHANNEL_URL = /^https:\/\/www\.youtube\.com\/channel\/(UC[A-Za-z0-9_-]{22})$/;
const AVATAR_PREFIXES = ["https://yt3.ggpht.com/", "https://yt3.googleusercontent.com/"];

type Rule = (value: unknown) => boolean;

/** 키 이름별 허용 규칙. 여기에 없는 키는 검사하지 않는다. */
const RULES = new Map<string, Rule>([
  ["channel_id", (v) => typeof v === "string" && CHANNEL_ID.test(v)],
  ["video_id", (v) => typeof v === "string" && VIDEO_ID.test(v)],
  ["url", (v) => typeof v === "string" && CHANNEL_URL.test(v)],
  [
    "avatar_url",
    (v) =>
      v === null || (typeof v === "string" && AVATAR_PREFIXES.some((p) => v.startsWith(p))),
  ],
  ["bg", (v) => typeof v === "string" && BG.test(v)],
]);

/**
 * JSON 값을 재귀로 훑어 허용 목록에 맞지 않는 값의 문제 목록을 돌려준다.
 *
 * @param node - 검사할 JSON 값
 * @param path - 이 값의 경로(문제 문자열 앞에 붙는다)
 * @returns 「<경로>: <키> 형식 오류」 문자열 목록(문제가 없으면 빈 배열)
 */
export function findBadValues(node: unknown, path: string): string[] {
  const problems: string[] = [];
  walk(node, path, problems);
  return problems;
}

/** 재귀 순회 본체. 문제는 out 에 쌓는다. */
function walk(node: unknown, path: string, out: string[]): void {
  if (Array.isArray(node)) {
    node.forEach((item, index) => walk(item, `${path}[${index}]`, out));
    return;
  }
  if (node === null || typeof node !== "object") return;
  for (const [key, value] of Object.entries(node)) {
    const rule = RULES.get(key);
    if (rule && !rule(value)) out.push(`${path}: ${key} 형식 오류`);
    walk(value, `${path}.${key}`, out);
  }
}
