// 요청 횟수 제한의 순수 함수 — KST 날짜, IP 해시, 판단. DB 는 db.ts 가 맡는다.

/** IP 하나가 하루에 낼 수 있는 요청 수(조건부 증가 한도). */
export const DAILY_LIMIT_PER_IP = 3;
/** 전체가 하루에 받는 요청 수. */
export const DAILY_LIMIT_TOTAL = 200;

const KST_OFFSET_MS = 9 * 60 * 60 * 1000;
const DAY_MS = 24 * 60 * 60 * 1000;

/** 주어진 시각의 KST 날짜(YYYY-MM-DD). */
export function kstDate(now: Date): string {
  return new Date(now.getTime() + KST_OFFSET_MS).toISOString().slice(0, 10);
}

/** YYYY-MM-DD 날짜를 n일 옮긴다(시간대와 무관하게 UTC 날짜 산술). */
export function shiftDay(day: string, n: number): string {
  return new Date(Date.parse(`${day}T00:00:00Z`) + n * DAY_MS).toISOString().slice(0, 10);
}

/**
 * IP · KST 날짜 · 비밀 소금을 SHA-256 으로 섞어 앞 32자(16진)만 돌려준다.
 * 원래 IP 는 어디에도 남지 않는다.
 */
export async function hashIp(ip: string, day: string, salt: string): Promise<string> {
  const data = new TextEncoder().encode(`${ip}|${day}|${salt}`);
  const digest = await crypto.subtle.digest("SHA-256", data);
  const hex = Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
  return hex.slice(0, 32);
}

/**
 * 횟수 제한의 IP 키. IPv4 는 그대로 두고, IPv6 는 앞 /64(앞 네 덩이)만 쓴다.
 * 한 회선이 주소를 바꿔 가며 한도를 넘지 못하게 하려는 것이다.
 * 형식이 맞지 않으면 원문을 그대로 돌려준다.
 */
export function ipRateKey(ip: string): string {
  if (!ip.includes(":")) return ip;
  const groups = expandIPv6(ip);
  if (groups === null) return ip;
  return groups.slice(0, 4).join(":");
}

/** IPv6 를 여덟 덩이(각 4자리 소문자 16진)로 펼친다. 형식이 틀리면 null. */
function expandIPv6(ip: string): string[] | null {
  const hasGap = ip.includes("::");
  if (hasGap && ip.indexOf("::") !== ip.lastIndexOf("::")) return null;
  const [headStr, tailStr] = hasGap ? ip.split("::") : [ip, undefined];
  const head = headStr === "" || headStr === undefined ? [] : headStr.split(":");
  const tail = tailStr === undefined || tailStr === "" ? [] : tailStr.split(":");
  // 끝에 IPv4 가 붙은 꼴(::ffff:1.2.3.4)은 두 덩이로 바꾼다.
  const expandTail = (parts: string[]): string[] | null => {
    const last = parts[parts.length - 1];
    if (last === undefined || !last.includes(".")) return parts;
    const octets = last.split(".").map((o) => Number(o));
    if (octets.length !== 4 || octets.some((o) => !Number.isInteger(o) || o < 0 || o > 255)) {
      return null;
    }
    const hi = ((octets[0] ?? 0) << 8) | (octets[1] ?? 0);
    const lo = ((octets[2] ?? 0) << 8) | (octets[3] ?? 0);
    return [...parts.slice(0, -1), hi.toString(16), lo.toString(16)];
  };
  const headParts = expandTail(head);
  const tailParts = expandTail(tail);
  if (headParts === null || tailParts === null) return null;
  const missing = 8 - headParts.length - tailParts.length;
  if (hasGap ? missing < 1 : missing !== 0) return null;
  const all = [...headParts, ...Array<string>(missing).fill("0"), ...tailParts];
  const hextet = /^[0-9a-f]{1,4}$/i;
  if (!all.every((g) => hextet.test(g))) return null;
  return all.map((g) => g.toLowerCase().padStart(4, "0"));
}
