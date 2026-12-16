// Gemini 웹 앱에 대본 지시문을 보내고 답을 읽는다 (ai-glasses-portal ego_gemini.mjs 를 본뜸).
// 작업 파일 경로는 pipeline/writer.py 의 gemini_web 이 __JOB__ 자리에 넣는다.
// 로그인 · 사람 확인 화면이면 우회하지 않고 {"blocked": "..."} 를 결과로 남기고 창을 사람에게 넘긴다(handOff).
const fs = await import("node:fs/promises");
const job = JSON.parse(await fs.readFile(__JOB__, "utf8"));
const save = (doc) => fs.writeFile(job.out, JSON.stringify(doc));
const BOX = "div.ql-editor[contenteditable=true]";
const BLOCKED = /accounts\.google\.com|consent\.google\.com|google\.com\/sorry/;
const task = await createTaskSpace(job.space);
let expired = false;

// 기다림: 옛 대기 호출 대신 페이지 안에서 시간이 지난 뒤 참이 되는 함수를 기다린다.
const pause = (page, ms) =>
  page.waitForFunction((t) => new Promise((resolve) => setTimeout(() => resolve(true), t)), ms, {
    timeout: ms + 10000,
  });

async function run() {
  const page = (await task.pages())[0] ?? (await task.newPage());
  await page.goto("https://gemini.google.com/app", { timeout: 40000 });
  if (BLOCKED.test(await page.url())) return { blocked: "Gemini 웹 앱 로그인이 풀렸거나 사람 확인 화면이 떴다" };
  try {
    await page.waitForSelector(BOX, { state: "visible", timeout: 30000 });
  } catch {
    return { blocked: "입력칸이 안 보인다 — 로그인 · 사람 확인 화면일 수 있다" };
  }
  const signedOut = await page.evaluate(() =>
    [...document.querySelectorAll("a,button")].some((e) => /^(로그인|Sign in)$/.test((e.innerText || "").trim())),
  );
  if (signedOut) return { blocked: "Gemini 웹 앱 로그인이 풀렸다" };
  await page.click(BOX, { label: "focus prompt box" });
  await page.keyboard.insertText(job.prompt);
  await pause(page, 1000);
  const typed = await page.evaluate((s) => document.querySelector(s)?.innerText.length ?? 0, BOX);
  if (typed < job.prompt.length * 0.95) return { error: "지시문이 입력칸에 다 들어가지 않았다" };
  if (expired) return { error: "제한 시간을 넘겼다" };
  await page.keyboard.press("Enter");
  let last = "";
  let same = 0;
  while (!expired) {
    await pause(page, 2000);
    const now = await page.evaluate(() => {
      const m = [...document.querySelectorAll("model-response")].at(-1);
      const busy = [...document.querySelectorAll("button[aria-label]")].some((b) =>
        /중지|stop/i.test(b.getAttribute("aria-label")),
      );
      const text = m?.querySelector("code")?.innerText || m?.querySelector("message-content")?.innerText || "";
      return { text, busy };
    });
    same = now.text && now.text === last ? same + 1 : 0;
    last = now.text;
    if (same >= 3 && !now.busy) return { text: now.text };
  }
  return { error: "제한 시간을 넘겼다" };
}

let timer;
let handed = false;
try {
  const limit = new Promise((resolve) => {
    timer = setTimeout(() => {
      expired = true;
      resolve({ error: "제한 시간을 넘겼다" });
    }, job.limit_ms);
  });
  const result = await Promise.race([run(), limit]);
  handed = Boolean(result?.blocked);
  await save(result);
} catch (e) {
  await save({ error: String(e?.message ?? e).slice(0, 200) });
} finally {
  clearTimeout(timer);
  // 막혔으면 창을 닫지 않고 사람에게 넘긴다 — 로그인 · 확인은 사람이 한다
  if (handed) await task.handOff();
  else await task.finish({ keep: [] });
}
