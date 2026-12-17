// TOP10 영상 화면 녹화 — show.html 의 window.__seek(초)를 프레임마다 불러 찍어 ffmpeg 로 mp4 를 만든다.
// node render.js <html> <out.mp4> --from 0 --to 60 [--fps 30]   · 구간 녹화
// node render.js <html> <폴더/> --frames 1.5,20,33              · 검토용 PNG
// puppeteer 는 본보기와 같이 전역 설치본(mermaid-cli 의 puppeteer)을 쓴다. 새 패키지는 설치하지 않는다.
const path = require("path"), fs = require("fs"), os = require("os");
const { spawn } = require("child_process"), { once } = require("events");

const NVM_PUPPETEER = path.join(os.homedir(), ".nvm/versions/node", process.version,
  "lib/node_modules/@mermaid-js/mermaid-cli/node_modules/puppeteer");
let puppeteer;
try { puppeteer = require(NVM_PUPPETEER); }
catch (e) { console.error("puppeteer 를 찾지 못함:", NVM_PUPPETEER); process.exit(1); }

const CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const FF = "/opt/homebrew/bin/ffmpeg";

const A = { _: [] }; const av = process.argv.slice(2);
for (let i = 0; i < av.length; i++) {
  if (av[i].startsWith("--")) A[av[i].slice(2)] = av[++i];
  else A._.push(av[i]);
}

(async () => {
  const [html, out] = A._;
  if (!html || !out) { console.error("사용법: node render.js <html> <out.mp4|폴더/> [--from --to | --frames]"); process.exit(1); }
  const fps = +(A.fps || 30);
  const br = await puppeteer.launch({ headless: true, executablePath: CHROME,
    args: ["--allow-file-access-from-files", "--hide-scrollbars", "--force-device-scale-factor=1"] });
  const pg = await br.newPage();
  const errs = [];
  pg.on("pageerror", e => errs.push("페이지 오류: " + e.message));
  pg.on("console", m => { if (m.type() === "error") errs.push("콘솔: " + m.text()); });
  await pg.setViewport({ width: 1920, height: 1080, deviceScaleFactor: 1 });
  await pg.goto("file://" + path.resolve(html), { waitUntil: "networkidle0", timeout: 60000 });
  await pg.evaluate(() => window.__ready);
  await pg.evaluate(() => document.fonts.ready);

  if (A.frames) {
    fs.mkdirSync(out, { recursive: true });
    for (const t of A.frames.split(",").map(Number)) {
      await pg.evaluate(x => window.__seek(x), t);
      await pg.screenshot({ path: path.join(out, `t${t.toFixed(1).padStart(6, "0")}.png`) });
    }
    console.log("frames ok", errs.length ? "오류: " + errs.join(" | ") : "오류 없음");
    br.close().catch(() => {}); process.exit(0);
  }

  const t0s = +A.from, t1s = +A.to;
  const n0 = Math.round(t0s * fps), n1 = Math.round(t1s * fps);
  const st = Date.now();
  const ff = spawn(FF, ["-nostdin", "-y", "-v", "error", "-f", "image2pipe", "-framerate", String(fps), "-c:v", "mjpeg", "-i", "-",
    "-vf", "scale=in_color_matrix=bt601:in_range=pc:out_color_matrix=bt709:out_range=tv,format=yuv420p",
    "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-r", String(fps),
    "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv", out],
    { stdio: ["pipe", "inherit", "inherit"] });
  for (let i = n0; i < n1; i++) {
    await pg.evaluate(x => window.__seek(x), i / fps);
    const buf = await pg.screenshot({ type: "jpeg", quality: 93, optimizeForSpeed: true });
    if (!ff.stdin.write(buf)) await once(ff.stdin, "drain");
    if ((i - n0) % (fps * 30) === 0) process.stderr.write(`  [${t0s}-${t1s}] ${(i / fps).toFixed(0)}s (${((Date.now() - st) / 1000).toFixed(0)}초)\n`);
  }
  ff.stdin.end();
  const [code] = await once(ff, "close");
  console.log(`render ${out} ${n1 - n0}프레임 ${((Date.now() - st) / 1000).toFixed(0)}초 ffmpeg=${code}`,
    errs.length ? "오류: " + errs.join(" | ") : "오류 없음");
  br.close().catch(() => {});
  process.exit(code !== 0 ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
