// 요청 Worker 진입점. `POST /api/request` 와 그 출처 확인용 `OPTIONS` 만 처리하고, 나머지는 404.
// 요청은 공개하지 않는다(읽는 주소 없음). 의존(오늘 날짜 · fetch)은 handle() 인자로 주입해 테스트한다.
import { validateRequest } from "../src/lib/requestRules";
import { type D1Database, insertRequest, pruneRate, reserveRate } from "./db";
import { DAILY_LIMIT_PER_IP, DAILY_LIMIT_TOTAL, hashIp, ipRateKey, kstDate, shiftDay } from "./rate";

/** 본문 상한(바이트). 계약: 4KB 이하. */
const MAX_BODY_BYTES = 4096;
const TURNSTILE_VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify";
/** 전체 횟수 줄의 키(IP 해시와 겹치지 않도록 해시 꼴이 아닌 글자). */
const TOTAL_RATE_KEY = "*";
const ENDPOINT = "/api/request";

/** Worker 환경 바인딩. 비밀값은 `wrangler secret put` 으로 넣는다. */
export interface WorkerEnv {
  DB?: D1Database;
  TURNSTILE_SECRET?: string;
  RATE_SALT?: string;
  /** 쉼표로 나눈 허용 출처(vars). */
  ALLOWED_ORIGINS?: string;
}

/** 바깥 의존: 오늘(KST) 날짜, fetch. */
export interface Deps {
  today: () => string;
  fetch: (url: string, init?: RequestInit) => Promise<Response>;
}

const BASE_HEADERS: Record<string, string> = {
  "Content-Type": "application/json; charset=utf-8",
  "Cache-Control": "no-store",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer",
  "X-Frame-Options": "DENY",
  "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
};

/** 허용 출처 목록을 Origin 꼴(https://host)로 읽는다. 잘못된 항목은 버린다. */
export function parseAllowedOrigins(raw: string | undefined): Set<string> {
  const out = new Set<string>();
  for (const part of (raw ?? "").split(",")) {
    const trimmed = part.trim();
    if (trimmed === "") continue;
    try {
      out.add(new URL(trimmed).origin);
    } catch {
      // 형식이 틀린 항목은 무시한다(허용하지 않는다).
    }
  }
  return out;
}

/** 응답 하나. 허용된 출처면 CORS 헤더를 그 출처로만 붙인다. */
function reply(status: number, body: unknown, allowedOrigin: string | null): Response {
  const headers: Record<string, string> = { ...BASE_HEADERS, Vary: "Origin" };
  if (allowedOrigin !== null) {
    headers["Access-Control-Allow-Origin"] = allowedOrigin;
    headers["Access-Control-Allow-Methods"] = "POST, OPTIONS";
    headers["Access-Control-Allow-Headers"] = "Content-Type";
  }
  return new Response(status === 204 ? null : JSON.stringify(body), { status, headers });
}

function notFound(): Response {
  return new Response("Not Found", { status: 404, headers: { "Cache-Control": "no-store" } });
}

/**
 * Turnstile 확인. 네트워크 오류 · 실패 응답은 모두 실패(false)로 본다.
 * 성공이어도 응답의 hostname 이 허용 출처의 host 목록에 없으면 실패다.
 */
async function verifyTurnstile(
  fetchFn: Deps["fetch"],
  secret: string,
  token: string,
  ip: string,
  allowedHosts: ReadonlySet<string>,
): Promise<boolean> {
  try {
    const res = await fetchFn(TURNSTILE_VERIFY_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ secret, response: token, remoteip: ip }),
    });
    const data = (await res.json()) as { success?: unknown; hostname?: unknown };
    return data.success === true && typeof data.hostname === "string" && allowedHosts.has(data.hostname);
  } catch {
    return false;
  }
}

/**
 * 본문을 스트림으로 읽되 상한을 넘는 순간 멈춘다(Content-Length 가 없거나 거짓이어도).
 * 상한을 넘으면 `null`.
 */
async function readBodyLimited(request: Request, max: number): Promise<string | null> {
  if (request.body === null) return "";
  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    total += value.byteLength;
    if (total > max) {
      await reader.cancel().catch(() => undefined);
      return null;
    }
    chunks.push(value);
  }
  const bytes = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    bytes.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return new TextDecoder().decode(bytes);
}

/** POST 처리: 출처 → 종류 → 크기 → JSON → 글 검사 → Turnstile → 횟수 예약 → 저장. */
async function postRequest(
  request: Request,
  env: WorkerEnv,
  deps: Deps,
  allowedOrigin: string,
  allowedHosts: ReadonlySet<string>,
): Promise<Response> {
  const ok = (status: number, body: unknown) => reply(status, body, allowedOrigin);

  // 1. Content-Type
  const mime = (request.headers.get("Content-Type") ?? "").split(";")[0]?.trim().toLowerCase();
  if (mime !== "application/json") return ok(415, { ok: false, error: "content_type" });

  // 2. 크기: 읽기 전에 Content-Length, 읽은 뒤 실제 바이트
  const declared = Number(request.headers.get("Content-Length"));
  if (Number.isFinite(declared) && declared > MAX_BODY_BYTES) {
    return ok(413, { ok: false, error: "too_large" });
  }
  const text = await readBodyLimited(request, MAX_BODY_BYTES);
  if (text === null) return ok(413, { ok: false, error: "too_large" });

  // 3. JSON
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    return ok(400, { ok: false, error: "invalid" });
  }

  // 4. 내용 검사(허용 칸 · 글 규칙 · 채널 주소 형식)
  const checked = validateRequest(parsed);
  if (!checked.ok) return ok(400, { ok: false, error: checked.error });

  // 5. Turnstile — 비밀값이 없으면 닫힌 쪽으로 실패. IP 가 없으면 횟수를 셀 수 없으니 닫힌 쪽(503).
  const ip = request.headers.get("CF-Connecting-IP") ?? "";
  if (ip === "") return ok(503, { ok: false, error: "unavailable" });
  const token = (parsed as { token: string }).token;
  if (!env.TURNSTILE_SECRET) return ok(403, { ok: false, error: "verify" });
  if (!(await verifyTurnstile(deps.fetch, env.TURNSTILE_SECRET, token, ip, allowedHosts))) {
    return ok(403, { ok: false, error: "verify" });
  }

  // 6. 횟수 제한 — 조건부 증가를 먼저 한다(확인 뒤 증가는 동시 요청에 뚫린다).
  //    IP 줄(3건) → 전체 줄(200건). 저장하는 것은 소금 섞은 IP 해시뿐이다.
  if (!env.RATE_SALT || !env.DB) return ok(503, { ok: false, error: "unavailable" });
  const today = deps.today();
  const v = checked.value;
  try {
    await pruneRate(env.DB, shiftDay(today, -1));
    // IPv6 는 앞 /64 로 묶어 센다.
    const ipHash = await hashIp(ipRateKey(ip), today, env.RATE_SALT);
    if (!(await reserveRate(env.DB, today, ipHash, DAILY_LIMIT_PER_IP))) {
      return ok(429, { ok: false, error: "rate" });
    }
    // 여기서 막히면 IP 칸은 이미 올라간 상태다 — 되돌리지 않는다.
    if (!(await reserveRate(env.DB, today, TOTAL_RATE_KEY, DAILY_LIMIT_TOTAL))) {
      return ok(429, { ok: false, error: "rate" });
    }
  } catch {
    return ok(503, { ok: false, error: "unavailable" });
  }

  // 7. 저장 — 해당 없는 칸은 null. 연락처 · IP 원문은 저장하지 않는다.
  try {
    await insertRequest(env.DB, {
      kind: v.kind,
      topic: v.kind === "topic" ? v.topic : null,
      conditions: v.kind === "topic" ? v.conditions : null,
      message: v.kind === "topic" ? v.message : null,
      channel: v.kind === "exclude" ? v.channel : null,
      reason: v.kind === "exclude" ? v.reason : null,
      created_at: new Date().toISOString(),
    });
  } catch {
    return ok(503, { ok: false, error: "unavailable" });
  }
  return ok(200, { ok: true });
}

/** 요청 처리 본체. 테스트는 이 함수를 직접 부른다. */
export async function handle(request: Request, env: WorkerEnv, deps: Deps): Promise<Response> {
  const url = new URL(request.url);
  if (url.pathname !== ENDPOINT) return notFound();

  const allowedOrigins = parseAllowedOrigins(env.ALLOWED_ORIGINS);
  const allowedHosts = new Set([...allowedOrigins].map((o) => new URL(o).hostname));
  const origin = request.headers.get("Origin");
  const allowedOrigin = origin !== null && allowedOrigins.has(origin) ? origin : null;

  if (request.method === "OPTIONS") {
    if (allowedOrigin === null) return reply(403, { ok: false, error: "origin" }, null);
    return reply(204, null, allowedOrigin);
  }
  if (request.method !== "POST") return notFound();
  if (allowedOrigin === null) return reply(403, { ok: false, error: "origin" }, null);
  return postRequest(request, env, deps, allowedOrigin, allowedHosts);
}

const worker = {
  async fetch(request: Request, env: WorkerEnv): Promise<Response> {
    return handle(request, env, {
      today: () => kstDate(new Date()),
      fetch: (url, init) => fetch(url, init),
    });
  },
};

export default worker;
