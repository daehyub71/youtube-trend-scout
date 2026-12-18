// @vitest-environment node
// 요청 Worker 시험. 가짜 D1 은 문장 종류를 흉내 내고 호출(문장 · 인자)을 기록한다. Turnstile 은 가짜 fetch.
import { describe, expect, it } from "vitest";

import { type D1Database, type D1PreparedStatement, type D1Result } from "./db";
import { type Deps, handle, parseAllowedOrigins, type WorkerEnv } from "./index";

const ORIGIN = "https://channel-radar-one.vercel.app";
const HOST = "channel-radar-one.vercel.app";
const TODAY = "2026-12-11";
const IP = "198.51.100.20";

interface Call {
  sql: string;
  args: unknown[];
}

/** 가짜 D1. 요청 저장 · 횟수 예약 · 정리를 흉내 낸다. */
function fakeDb(options: { delay?: boolean; fail?: boolean } = {}) {
  const calls: Call[] = [];
  const rates = new Map<string, number>();
  const inserted: unknown[][] = [];
  let nextId = 1;

  function exec(sql: string, args: unknown[]): D1Result {
    if (options.fail) throw new Error("SQLITE_INTERNAL secret detail");
    calls.push({ sql, args: [...args] });
    if (sql.startsWith("INSERT INTO requests")) {
      inserted.push(args);
      const id = nextId++;
      return { results: [], success: true, meta: { last_row_id: id, changes: 1 } };
    }
    if (sql.startsWith("DELETE FROM request_rate")) {
      return { results: [], success: true, meta: { changes: 0 } };
    }
    if (sql.startsWith("INSERT INTO request_rate")) {
      const [day, key, limit] = args as [string, string, number];
      const k = `${day}|${key}`;
      const cur = rates.get(k);
      if (cur === undefined) {
        rates.set(k, 1);
        return { results: [], success: true, meta: { changes: 1 } };
      }
      if (cur < limit) {
        rates.set(k, cur + 1);
        return { results: [], success: true, meta: { changes: 1 } };
      }
      return { results: [], success: true, meta: { changes: 0 } };
    }
    throw new Error(`가짜 D1 이 모르는 문장: ${sql}`);
  }

  async function run(sql: string, args: unknown[]): Promise<D1Result> {
    if (options.delay) await new Promise((r) => setTimeout(r, Math.random() * 3));
    return exec(sql, args);
  }

  function prepare(sql: string): D1PreparedStatement {
    let bound: unknown[] = [];
    const stmt: D1PreparedStatement = {
      bind(...values: unknown[]) {
        bound = values;
        return stmt;
      },
      async first() {
        return null;
      },
      async all<T>() {
        return { results: [] as T[], success: true, meta: {} };
      },
      run: () => run(sql, bound),
    };
    return stmt;
  }

  const db: D1Database = {
    prepare,
    async batch(statements: D1PreparedStatement[]) {
      const out: D1Result[] = [];
      for (const s of statements) out.push(await s.run());
      return out;
    },
  };
  return {
    db,
    calls,
    inserted,
    /** 전체 한도 줄을 미리 찬 상태로 만든다. */
    fillTotal(n: number) {
      rates.set(`${TODAY}|*`, n);
    },
  };
}

/** 가짜 Turnstile fetch. 호출 횟수를 센다. */
function fakeFetch(result: unknown, options: { throws?: boolean } = {}) {
  const bodies: string[] = [];
  const fn: Deps["fetch"] = async (_url, init) => {
    bodies.push(String(init?.body ?? ""));
    if (options.throws) throw new Error("network down");
    return new Response(JSON.stringify(result), { headers: { "Content-Type": "application/json" } });
  };
  return { fn, bodies };
}

const OK_TURNSTILE = { success: true, hostname: HOST };

function env(db: D1Database | undefined, extra: Partial<WorkerEnv> = {}): WorkerEnv {
  return {
    DB: db,
    TURNSTILE_SECRET: "secret-example",
    RATE_SALT: "salt-example",
    ALLOWED_ORIGINS: `${ORIGIN},https://channel-radar-scout-dash.vercel.app`,
    ...extra,
  };
}

function post(body: unknown, headers: Record<string, string> = {}, rawBody?: string): Request {
  return new Request("https://request.example/api/request", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Origin: ORIGIN,
      "CF-Connecting-IP": IP,
      ...headers,
    },
    body: rawBody ?? JSON.stringify(body),
  });
}

const TOPIC = { kind: "topic", topic: "긴 영상 등산", conditions: "", message: "", token: "tok-example" };
const EXCLUDE = { kind: "exclude", channel: "@example", reason: "", token: "tok-example" };

function deps(fetchFn: Deps["fetch"]): Deps {
  return { today: () => TODAY, fetch: fetchFn };
}

describe("라우팅", () => {
  it("request_route_other_paths_are_404", async () => {
    const f = fakeFetch(OK_TURNSTILE);
    const res = await handle(
      new Request("https://request.example/api/other", { method: "POST", headers: { Origin: ORIGIN } }),
      env(fakeDb().db),
      deps(f.fn),
    );
    expect(res.status).toBe(404);
  });

  it("request_route_get_is_404_no_listing", async () => {
    const res = await handle(
      new Request("https://request.example/api/request", { headers: { Origin: ORIGIN } }),
      env(fakeDb().db),
      deps(fakeFetch(OK_TURNSTILE).fn),
    );
    expect(res.status).toBe(404);
  });
});

describe("출처 확인", () => {
  it("request_origin_disallowed_post_is_403_and_no_fetch", async () => {
    const f = fakeFetch(OK_TURNSTILE);
    const req = post(TOPIC, { Origin: "https://evil.example" });
    const res = await handle(req, env(fakeDb().db), deps(f.fn));
    expect(res.status).toBe(403);
    expect((await res.json()) as unknown).toEqual({ ok: false, error: "origin" });
    expect(f.bodies.length).toBe(0);
    expect(res.headers.get("Access-Control-Allow-Origin")).toBeNull();
  });

  it("request_origin_options_echoes_only_allowed_origin", async () => {
    const ok = await handle(
      new Request("https://request.example/api/request", { method: "OPTIONS", headers: { Origin: ORIGIN } }),
      env(fakeDb().db),
      deps(fakeFetch(OK_TURNSTILE).fn),
    );
    expect(ok.status).toBe(204);
    expect(ok.headers.get("Access-Control-Allow-Origin")).toBe(ORIGIN);
    expect(ok.headers.get("Access-Control-Allow-Methods")).toBe("POST, OPTIONS");
    expect(ok.headers.get("Access-Control-Allow-Headers")).toBe("Content-Type");
    expect(ok.headers.get("Vary")).toBe("Origin");

    const bad = await handle(
      new Request("https://request.example/api/request", { method: "OPTIONS", headers: { Origin: "https://evil.example" } }),
      env(fakeDb().db),
      deps(fakeFetch(OK_TURNSTILE).fn),
    );
    expect(bad.status).toBe(403);
    expect(bad.headers.get("Access-Control-Allow-Origin")).toBeNull();
  });

  it("request_origin_parses_list_and_skips_bad_entries", () => {
    const set = parseAllowedOrigins(` ${ORIGIN} , not a url ,https://x.example/path `);
    expect([...set].sort()).toEqual([ORIGIN, "https://x.example"].sort());
  });
});

describe("요청 형식", () => {
  it("request_body_wrong_content_type_is_415", async () => {
    const res = await handle(post(TOPIC, { "Content-Type": "text/plain" }), env(fakeDb().db), deps(fakeFetch(OK_TURNSTILE).fn));
    expect(res.status).toBe(415);
  });

  it("request_body_declared_too_large_is_413", async () => {
    const res = await handle(
      post(TOPIC, { "Content-Length": "5000" }, JSON.stringify(TOPIC)),
      env(fakeDb().db),
      deps(fakeFetch(OK_TURNSTILE).fn),
    );
    expect(res.status).toBe(413);
  });

  it("request_body_streamed_over_limit_is_413_without_content_length", async () => {
    const big = JSON.stringify({ ...TOPIC, message: "가".repeat(3000) });
    const req = new Request("https://request.example/api/request", {
      method: "POST",
      headers: { "Content-Type": "application/json", Origin: ORIGIN, "CF-Connecting-IP": IP },
      body: big,
    });
    const res = await handle(req, env(fakeDb().db), deps(fakeFetch(OK_TURNSTILE).fn));
    expect(res.status).toBe(413);
  });

  it("request_body_invalid_json_is_400", async () => {
    const res = await handle(post(null, {}, "{not json"), env(fakeDb().db), deps(fakeFetch(OK_TURNSTILE).fn));
    expect(res.status).toBe(400);
    expect(await res.json()).toEqual({ ok: false, error: "invalid" });
  });

  it("request_body_forbidden_content_is_400_and_no_turnstile_call", async () => {
    const f = fakeFetch(OK_TURNSTILE);
    const res = await handle(post({ ...TOPIC, topic: "카톡 아이디 abc123" }), env(fakeDb().db), deps(f.fn));
    expect(res.status).toBe(400);
    expect(await res.json()).toEqual({ ok: false, error: "forbidden_content" });
    expect(f.bodies.length).toBe(0);
  });

  it("request_body_unknown_key_is_400", async () => {
    const res = await handle(post({ ...TOPIC, extra: 1 }), env(fakeDb().db), deps(fakeFetch(OK_TURNSTILE).fn));
    expect(res.status).toBe(400);
    expect(await res.json()).toEqual({ ok: false, error: "invalid" });
  });
});

describe("Turnstile", () => {
  it("request_turnstile_failure_is_403_verify", async () => {
    const res = await handle(post(TOPIC), env(fakeDb().db), deps(fakeFetch({ success: false, hostname: HOST }).fn));
    expect(res.status).toBe(403);
    expect(await res.json()).toEqual({ ok: false, error: "verify" });
  });

  it("request_turnstile_hostname_mismatch_is_403", async () => {
    const res = await handle(
      post(TOPIC),
      env(fakeDb().db),
      deps(fakeFetch({ success: true, hostname: "evil.example" }).fn),
    );
    expect(res.status).toBe(403);
  });

  it("request_turnstile_network_error_fails_closed", async () => {
    const res = await handle(post(TOPIC), env(fakeDb().db), deps(fakeFetch(null, { throws: true }).fn));
    expect(res.status).toBe(403);
  });

  it("request_turnstile_missing_secret_fails_closed", async () => {
    const f = fakeFetch(OK_TURNSTILE);
    const res = await handle(post(TOPIC), env(fakeDb().db, { TURNSTILE_SECRET: undefined }), deps(f.fn));
    expect(res.status).toBe(403);
    expect(f.bodies.length).toBe(0);
  });

  it("request_turnstile_sends_secret_token_and_ip", async () => {
    const f = fakeFetch(OK_TURNSTILE);
    await handle(post(TOPIC), env(fakeDb().db), deps(f.fn));
    const sent = JSON.parse(f.bodies[0] ?? "{}") as Record<string, string>;
    expect(sent).toEqual({ secret: "secret-example", response: "tok-example", remoteip: IP });
  });
});

describe("횟수 제한과 저장", () => {
  it("request_success_stores_topic_row_without_ip", async () => {
    const d = fakeDb();
    const res = await handle(post(TOPIC), env(d.db), deps(fakeFetch(OK_TURNSTILE).fn));
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ ok: true });
    expect(d.inserted.length).toBe(1);
    expect(d.inserted[0]).toEqual(["topic", "긴 영상 등산", "", "", null, null, expect.any(String)]);
    const everything = JSON.stringify(d.calls);
    expect(everything.includes(IP)).toBe(false);
  });

  it("request_success_stores_exclude_row", async () => {
    const d = fakeDb();
    const res = await handle(post(EXCLUDE), env(d.db), deps(fakeFetch(OK_TURNSTILE).fn));
    expect(res.status).toBe(200);
    expect(d.inserted[0]?.slice(0, 6)).toEqual(["exclude", null, null, null, "@example", ""]);
  });

  it("request_rate_fourth_request_from_same_ip_is_429", async () => {
    const d = fakeDb();
    const f = fakeFetch(OK_TURNSTILE);
    const statuses: number[] = [];
    for (let i = 0; i < 4; i++) {
      statuses.push((await handle(post(TOPIC), env(d.db), deps(f.fn))).status);
    }
    expect(statuses).toEqual([200, 200, 200, 429]);
    expect(d.inserted.length).toBe(3);
  });

  it("request_rate_twenty_concurrent_from_one_ip_accept_exactly_three", async () => {
    const d = fakeDb({ delay: true });
    const f = fakeFetch(OK_TURNSTILE);
    const results = await Promise.all(
      Array.from({ length: 20 }, () => handle(post(TOPIC), env(d.db), deps(f.fn))),
    );
    const accepted = results.filter((r) => r.status === 200).length;
    expect(accepted).toBe(3);
    expect(d.inserted.length).toBe(3);
  });

  it("request_rate_daily_total_cap_is_429_rate", async () => {
    const d = fakeDb();
    d.fillTotal(200);
    const res = await handle(post(TOPIC), env(d.db), deps(fakeFetch(OK_TURNSTILE).fn));
    expect(res.status).toBe(429);
    expect(await res.json()).toEqual({ ok: false, error: "rate" });
    expect(d.inserted.length).toBe(0);
  });

  it("request_rate_prunes_old_rows_on_each_post", async () => {
    const d = fakeDb();
    await handle(post(TOPIC), env(d.db), deps(fakeFetch(OK_TURNSTILE).fn));
    const prune = d.calls.find((c) => c.sql.startsWith("DELETE FROM request_rate"));
    expect(prune?.args).toEqual(["2026-12-10"]);
  });

  it("request_rate_missing_salt_is_503", async () => {
    const d = fakeDb();
    const res = await handle(post(TOPIC), env(d.db, { RATE_SALT: undefined }), deps(fakeFetch(OK_TURNSTILE).fn));
    expect(res.status).toBe(503);
    expect(d.inserted.length).toBe(0);
  });

  it("request_db_error_does_not_leak_detail", async () => {
    const res = await handle(post(TOPIC), env(fakeDb({ fail: true }).db), deps(fakeFetch(OK_TURNSTILE).fn));
    expect(res.status).toBe(503);
    const text = await res.text();
    expect(text.includes("SQLITE")).toBe(false);
  });
});
