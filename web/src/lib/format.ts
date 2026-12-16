// 낭독 · 화면 공용 한국어 수 표기와 날짜 표기.
// pipeline/numfmt.py 의 규칙을 그대로 옮겼다: 1000만 미만과 1억 이상은 유효 숫자 3자리,
// 1000만~1억은 만 단위로 반올림한다. 예: 22400 → 「2만 2천4백」, 45470000 → 「4,547만」.

const MAN = 10_000;
const EOK = 100_000_000;
const SIG_LIMIT = 10_000_000;

/** 10 의 거듭제곱 정수. */
function pow10(exp: number): number {
  return 10 ** exp;
}

/** 유효 숫자 digits 자리로 반올림(절반 올림). */
function roundSig(n: number, digits = 3): number {
  if (n === 0) return 0;
  const exp = String(Math.trunc(n)).length - digits;
  if (exp <= 0) return n;
  const unit = pow10(exp);
  return Math.floor((n + Math.floor(unit / 2)) / unit) * unit;
}

/** 0 < x < 10000 을 「8천850」 · 「4백」 · 「845」 꼴로 쓴다. */
function chunk(x: number): string {
  const thousands = Math.floor(x / 1000);
  const rest = x % 1000;
  let text = thousands ? `${thousands}천` : "";
  if (rest) {
    text += rest % 100 === 0 ? `${rest / 100}백` : String(rest);
  }
  return text;
}

/** 3자리마다 쉼표(「4,547」). */
function withComma(n: number): string {
  return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/**
 * 정수를 낭독용 한국어 수 표기로 바꾼다.
 *
 * @param n 0 이상의 정수.
 * @returns 「2만 2천4백」처럼 만 · 억 단위를 쓴 문자열.
 * @throws 음수이면 Error.
 */
export function spokenCount(n: number): string {
  if (n < 0) throw new Error("음수는 표기하지 않는다");
  const value = n < SIG_LIMIT || n >= EOK ? roundSig(n) : Math.floor((n + MAN / 2) / MAN) * MAN;
  if (value < MAN) return value ? chunk(value) : "0";
  const eok = Math.floor(value / EOK);
  const restEok = value % EOK;
  const man = Math.floor(restEok / MAN);
  const rest = restEok % MAN;
  const parts: string[] = [];
  if (eok) parts.push(`${eok}억`);
  if (man) parts.push(eok ? `${chunk(man)}만` : `${withComma(man)}만`);
  if (rest) parts.push(chunk(rest));
  return parts.join(" ");
}

/** 서울 시각 구성 요소를 뽑는다. */
function seoulParts(iso: string): Record<string, string> {
  const formatter = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Seoul",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  const out: Record<string, string> = {};
  for (const part of formatter.formatToParts(new Date(iso))) {
    out[part.type] = part.value;
  }
  return out;
}

/**
 * ISO 시각을 서울 날짜 「2026-12-15」로 쓴다.
 *
 * @param iso ISO 8601 날짜 또는 날짜시각.
 * @returns YYYY-MM-DD (Asia/Seoul).
 */
export function formatDate(iso: string): string {
  const p = seoulParts(iso);
  return `${p.year}-${p.month}-${p.day}`;
}

/**
 * ISO 시각을 서울 「12-15 06:30」 꼴로 쓴다(기준 시각 표식).
 *
 * @param iso ISO 8601 날짜시각.
 * @returns MM-DD HH:mm (Asia/Seoul).
 */
export function formatAsof(iso: string): string {
  const p = seoulParts(iso);
  return `${p.month}-${p.day} ${p.hour}:${p.minute}`;
}

/**
 * 구독자 · 조회수 같은 수를 쉼표 표기로 쓴다.
 *
 * @param n 0 이상의 정수.
 * @returns 「12,300」 꼴.
 */
export function formatNumber(n: number): string {
  return withComma(Math.trunc(n));
}

/** 소수 첫째 자리로 반올림하고 「.0」은 뗀다. */
function oneDecimal(x: number): string {
  const r = Math.round(x * 10) / 10;
  return Number.isInteger(r) ? String(r) : r.toFixed(1);
}

/**
 * 화면용 짧은 수 표기(시안 「12.4만」 · 「3,120만」 · 「1.2억」).
 * 1만 미만은 쉼표, 100만 미만은 만 단위 소수 한 자리, 1억 미만은 만 단위 정수, 그 위는 억 단위 소수 한 자리.
 *
 * @param n 0 이상의 수.
 * @returns 짧은 한국어 수 표기.
 * @throws 음수이면 Error.
 */
export function compactCount(n: number): string {
  if (n < 0) throw new Error("음수는 표기하지 않는다");
  const v = Math.trunc(n);
  if (v < MAN) return withComma(v);
  const man = v / MAN;
  if (man < 100) return `${oneDecimal(man)}만`;
  const manInt = Math.round(man);
  if (manInt < 10_000) return `${withComma(manInt)}만`;
  return `${oneDecimal(v / EOK)}억`;
}
