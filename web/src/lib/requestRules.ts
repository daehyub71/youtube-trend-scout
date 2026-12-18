// 주제 · 제외 요청 글 규칙 한 벌 — 폼(validateDraft)과 Worker(validateRequest)가 함께 쓴다.
// 순수 함수만 둔다(DOM · Node API 금지): Worker 번들에서도 돌아야 한다.

/** 요청 종류. */
export type RequestKind = "topic" | "exclude";

/** 주제 요청 본문(토큰 제외). */
export interface TopicFields {
  topic: string;
  conditions: string;
  message: string;
}

/** 제외 요청 본문(토큰 제외). */
export interface ExcludeFields {
  channel: string;
  reason: string;
}

/** 검사를 통과한 요청 값. 글은 cleanText 를 거친 값이다. */
export type RequestInput = ({ kind: "topic" } & TopicFields) | ({ kind: "exclude" } & ExcludeFields);

/** 검사 실패. `field` 는 문제 칸 이름, `message` 는 한국어 한 줄. */
export interface ValidationFailure {
  ok: false;
  error: "invalid" | "forbidden_content";
  field: string;
  message: string;
}

export type ValidationResult = { ok: true; value: RequestInput } | ValidationFailure;

/** 금지 내용 종류. null 이면 통과. */
export type ForbiddenKind = "control" | "invisible" | "link" | "phone" | "email" | "contact" | "html";

/** Turnstile 응답 토큰 길이 상한(글자 수). */
const TOKEN_MAX = 2048;

/** 칸별 길이(글자 수, 코드 포인트 기준). */
const LIMITS = {
  topic: [1, 100],
  conditions: [0, 200],
  message: [0, 500],
  channel: [1, 200],
  reason: [0, 500],
} as const;

const LABELS: Record<keyof typeof LIMITS, string> = {
  topic: "주제",
  conditions: "조건",
  message: "하고 싶은 말",
  channel: "채널 주소",
  reason: "이유",
};

const ALLOWED_KEYS: Record<RequestKind, ReadonlySet<string>> = {
  topic: new Set(["kind", "topic", "conditions", "message", "token"]),
  exclude: new Set(["kind", "channel", "reason", "token"]),
};

/**
 * 저장 · 전송 전 글을 정리한다: NFKC → 줄바꿈 · 탭 · U+2028/2029 를 공백으로 →
 * 연속 공백 하나로 → 앞뒤 공백 제거. 검사와 저장은 이 결과로 한다.
 */
export function cleanText(raw: string): string {
  return raw
    .normalize("NFKC")
    .replace(/[\n\r\t\u2028\u2029]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

// 한글 숫자 글자 → 숫자. 「공일공」「일이삼사」처럼 세 글자 이상 이어진 곳만 바꾼다.
const KOREAN_DIGIT: Readonly<Record<string, string>> = {
  공: "0", 영: "0", 일: "1", 이: "2", 삼: "3", 사: "4", 오: "5",
  육: "6", 칠: "7", 팔: "8", 구: "9",
};
const KOREAN_DIGIT_RUN_RE = /[공영일이삼사오육칠팔구]{3,}/g;
const UNICODE_DIGIT_RE = /\p{Nd}/gu;
const DIGIT_CHAR_RE = /^\p{Nd}$/u;

/** 유니코드 숫자 한 글자의 값(0~9). 같은 숫자 묶음의 시작점에서 센다(아랍 · 전각 등). */
function unicodeDigitValue(ch: string): number {
  const cp = ch.codePointAt(0) ?? 0;
  let start = cp;
  while (start > 0 && DIGIT_CHAR_RE.test(String.fromCodePoint(start - 1))) start--;
  return (cp - start) % 10;
}

/** 검사용 사본: 한글 숫자 묶음과 모든 유니코드 숫자를 ASCII 숫자로 바꾼다. */
function asciiDigitsForPhone(text: string): string {
  const koreanDone = text.replace(KOREAN_DIGIT_RUN_RE, (run) =>
    Array.from(run, (ch) => KOREAN_DIGIT[ch] ?? ch).join(""),
  );
  return koreanDone.replace(UNICODE_DIGIT_RE, (ch) => String(unicodeDigitValue(ch)));
}

// 보이지 않는 글자: 서식 문자(Cf) · 빈 한글 채움 · 점자 빈칸 · 소프트 하이픈.
const INVISIBLE_EXTRA_RE = /[ㅤᅟᅠﾠ⠀­]/u;
const FORMAT_CHAR_RE = /\p{Cf}/u;
// NFKC 는 결합 문자를 앞 글자에 붙이므로 결합 연속은 분해형(NFD)에서 센다.
const COMBINING_RUN_RE = /[\p{Mn}\p{Me}]{3,}/u;
const VISIBLE_RE = /[\p{L}\p{N}]/u;
const CONTROL_RE = /\p{Cc}/u;
const HTML_RE = /[<>]/;
const EMAIL_RE = /@|\(at\)|\[at\]|골뱅이/i;
const LINK_RE = /http|hxxp|www\.|:\/\/|\[\.\]|\(\.\)/i;
const LINK_WORD_RE = /(?:점|dot)\s*(?:com|net|kr|co)(?!\p{L})/iu;
const LINK_DOMAIN_RE =
  /[\p{L}\p{N}-]{2,}\s*[.。．]\s*(?:com|net|org|kr|co|io|me|shop|store|site|top|cc|tv|vip|link|online|click|jp|cn|ru|xyz|ai|ly|gl|la|do|biz|info|app|dev|page|한국)(?!\p{L})/iu;
// 전화번호 ①: 0 으로 시작 · 구분자 섞인 지역 · 국번 · 번호.
const PHONE_LOCAL_RE = /(?<!\d)0\d{1,2}[\s\-.)(~/_,*]*\d{3,4}[\s\-.)(~/_,*]*\d{4}(?!\d)/;
// 전화번호 ②: 1588 · 1544 같은 대표번호 꼴.
const PHONE_REPRESENTATIVE_RE = /(?<!\d)1[5-8]\d{2}[\s\-.]*\d{4}(?!\d)/;
// 전화번호 ③: 구분자(공백 · 하이픈 · 점)만 낀 숫자가 합쳐 아홉 자리 이상.
const DIGIT_RUN_RE = /\d+(?:[\s\-.]+\d+)*/g;
// 메신저 낱말만으로는 막지 않는다 — 「인스타 릴스」 「텔레그램 봇」 같은 주제 요청이 있다(12-18).
// 낱말 뒤에 아이디가 붙은 경우(「카톡: abc12」 「인스타 아이디 abc12」)와 오픈채팅만 막는다.
const CONTACT_RE =
  /오픈\s*채팅|오픈톡|(?:카톡|카카오톡|카카오|kakao|텔레그램|telegram|인스타그램|인스타|instagram|insta|라인|line|위챗|wechat|디엠|\bDM\b)\s*(?:(?:아이디|id)\s*[:：]?|[:：])\s*@?[a-z0-9_.]{3,}|아이디\s*[:：]?\s*[a-z0-9_.]{3,}/i;

/**
 * 글 하나의 금지 내용 종류를 돌려준다. 없으면 null. 빈 글은 통과(선택 칸).
 * 검사 전에 NFKC 를 한 번 더 건다(이미 cleanText 를 거친 값이면 바뀌지 않는다).
 *
 * @param text cleanText 를 거친 글.
 */
export function findForbidden(text: string): ForbiddenKind | null {
  const value = text.normalize("NFKC");
  if (value === "") return null;
  if (CONTROL_RE.test(value)) return "control";
  if (
    FORMAT_CHAR_RE.test(value) ||
    INVISIBLE_EXTRA_RE.test(value) ||
    COMBINING_RUN_RE.test(value.normalize("NFD")) ||
    !VISIBLE_RE.test(value)
  ) {
    return "invisible";
  }
  if (HTML_RE.test(value)) return "html";
  if (EMAIL_RE.test(value)) return "email";
  const spaceless = value.replace(/\s+/g, "");
  if (
    LINK_RE.test(value) ||
    LINK_WORD_RE.test(value) ||
    LINK_DOMAIN_RE.test(value) ||
    LINK_RE.test(spaceless)
  ) {
    return "link";
  }
  const digits = asciiDigitsForPhone(value);
  if (PHONE_LOCAL_RE.test(digits) || PHONE_REPRESENTATIVE_RE.test(digits)) return "phone";
  for (const run of digits.match(DIGIT_RUN_RE) ?? []) {
    if (run.replace(/\D/g, "").length >= 9) return "phone";
  }
  if (CONTACT_RE.test(value)) return "contact";
  return null;
}

const FORBIDDEN_MESSAGE: Readonly<Record<ForbiddenKind, string>> = {
  control: "보이지 않는 조절 문자는 넣을 수 없습니다",
  invisible: "보이지 않는 글자가 들어 있습니다",
  link: "링크는 넣을 수 없습니다 — 점(.)이 든 주소 꼴을 빼 주세요",
  phone: "전화번호는 넣을 수 없습니다",
  email: "메일 주소는 넣을 수 없습니다",
  contact: "연락처 · 메신저 아이디는 넣을 수 없습니다",
  html: "< 나 > 는 쓸 수 없습니다",
};

/** 금지 종류를 한국어 한 줄로. 칸마다 문구를 바꾸지 않는다(같은 규칙 → 같은 말). */
export function forbiddenMessage(kind: ForbiddenKind): string {
  return FORBIDDEN_MESSAGE[kind];
}

// 유튜브 핸들: 문자 · 숫자 · 점 · 밑줄 · 하이픈(한글 핸들도 허용), 3~30자.
const HANDLE_RE = /^@[\p{L}\p{N}._-]{3,30}$/u;
// 채널 주소: https, youtube.com 또는 www · m 하위 도메인, @핸들 · /channel/UC… · /c/… 꼴. 뒤에 질의 · 조각 · 긴 꼬리는 허용하지 않는다(끝의 / 만 허용).
const CHANNEL_URL_RE =
  /^https:\/\/(?:www\.|m\.)?youtube\.com\/(?:@[\p{L}\p{N}._-]{3,30}|channel\/UC[A-Za-z0-9_-]{22}|c\/[^\s/?#]{1,100})\/?$/u;

/** 채널 주소(또는 @핸들)인지 본다. 금지 내용 검사는 따로 한다. */
export function isChannelReference(text: string): boolean {
  return HANDLE_RE.test(text) || CHANNEL_URL_RE.test(text);
}

function fail(field: string, message: string, error: ValidationFailure["error"] = "invalid"): ValidationFailure {
  return { ok: false, error, field, message };
}

/** 글 칸 하나: 빈 값 · 길이 · 금지 내용. 저장할 값은 cleanText 결과. */
function readText(raw: unknown, field: keyof typeof LIMITS): { ok: true; text: string } | ValidationFailure {
  const [min, max] = LIMITS[field];
  const label = LABELS[field];
  if (raw === undefined || raw === null) {
    if (min === 0) return { ok: true, text: "" };
    return fail(field, `${label} 을(를) 적어 주세요.`);
  }
  if (typeof raw !== "string") return fail(field, `${label} 형식이 맞지 않습니다.`);
  const text = cleanText(raw);
  const length = [...text].length;
  if (length < min || length > max) {
    return fail(field, `${label} 은(는) ${min === 0 ? "" : `${min}~`}${max}자 이내로 적어 주세요.`);
  }
  const kind = findForbidden(text);
  if (kind !== null) return fail(field, forbiddenMessage(kind), "forbidden_content");
  return { ok: true, text };
}

/** 채널 칸: 형식이 맞아야 하고, 제어 · 보이지 않는 글자 · < > 는 금지. 링크 꼴은 당연히 허용한다. */
function readChannel(raw: unknown): { ok: true; text: string } | ValidationFailure {
  const [min, max] = LIMITS.channel;
  if (typeof raw !== "string") return fail("channel", "채널 주소 형식이 맞지 않습니다.");
  const text = cleanText(raw);
  const length = [...text].length;
  if (length < min || length > max) {
    return fail("channel", `채널 주소는 ${max}자 이내로 적어 주세요.`);
  }
  const kind = findForbidden(text);
  if (kind === "control" || kind === "invisible" || kind === "html") {
    return fail("channel", forbiddenMessage(kind), "forbidden_content");
  }
  if (!isChannelReference(text)) {
    return fail("channel", "유튜브 채널 주소(https://www.youtube.com/@...)나 @핸들만 적어 주세요.");
  }
  return { ok: true, text };
}

/**
 * 요청 본문의 글 칸만 검사한다(토큰 · 알 수 없는 칸 검사는 하지 않는다). 폼이 보내기 전에 쓴다.
 * 첫 번째 문제 칸에서 멈춘다.
 */
export function validateDraft(input: unknown): ValidationResult {
  if (!isRecord(input)) return fail("body", "요청 내용 형식이 맞지 않습니다.");
  if (input.kind === "topic") {
    const topic = readText(input.topic, "topic");
    if (!topic.ok) return topic;
    const conditions = readText(input.conditions, "conditions");
    if (!conditions.ok) return conditions;
    const message = readText(input.message, "message");
    if (!message.ok) return message;
    return {
      ok: true,
      value: { kind: "topic", topic: topic.text, conditions: conditions.text, message: message.text },
    };
  }
  if (input.kind === "exclude") {
    const channel = readChannel(input.channel);
    if (!channel.ok) return channel;
    const reason = readText(input.reason, "reason");
    if (!reason.ok) return reason;
    return { ok: true, value: { kind: "exclude", channel: channel.text, reason: reason.text } };
  }
  return fail("kind", "요청 종류가 맞지 않습니다.");
}

/**
 * Worker 가 받는 요청 전체를 검사한다: 허용 칸만 있는지, 토큰이 있는지, 글 칸이 맞는지.
 * 토큰 자체의 진위는 Turnstile 확인(index.ts)이 본다.
 */
export function validateRequest(input: unknown): ValidationResult {
  if (!isRecord(input)) return fail("body", "요청 내용 형식이 맞지 않습니다.");
  const allowed = input.kind === "topic" || input.kind === "exclude" ? ALLOWED_KEYS[input.kind] : null;
  if (allowed === null) return fail("kind", "요청 종류가 맞지 않습니다.");
  for (const key of Object.keys(input)) {
    if (!allowed.has(key)) return fail(key, "알 수 없는 칸이 있습니다.");
  }
  const token = input.token;
  if (typeof token !== "string" || token.length < 1 || token.length > TOKEN_MAX) {
    return fail("token", "확인이 필요합니다. 확인을 마친 뒤 다시 보내 주세요.");
  }
  return validateDraft(input);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
