"""TOP10 영상 조립 CLI — 작업 폴더 준비 · 음성 길이 · 미리보기 · 녹화 · 소리 합성 · 설명란.

사용: python -m pipeline.video_build <prep|tl|preview|render|mix|desc> --episode <key>

작업 폴더는 저장소 밖 `~/.cache/youtube-trend-scout/video/<key>/` 이다. 외부 명령(ffmpeg · ffprobe · node)은
subprocess 로 부른다. 음성 생성(local_tts)은 사람(주 세션)이 돌리고, 여기서는 tts.py 만 쓴다.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any, Final

from pipeline.paths import cache_dir
from pipeline.schema import Episode, Script
from pipeline.schema_io import episode_from_dict, script_from_dict
from pipeline.script import display_name
from pipeline.video_plan import (
    BLOCK_KEYS,
    THEMES,
    card_lines,
    chapters,
    description,
    estimate_seconds,
    make_blocks,
    srt,
    timeline,
    video_data,
)

ROOT: Final[Path] = Path(__file__).resolve().parents[1]
# 유튜브 카드 한도(영상당)
CARD_MAX: Final[int] = 5
SHOW_SRC: Final[Path] = ROOT / "video" / "show.html"
ORDINALS: Final[tuple[str, ...]] = ("첫", "둘째", "셋째", "넷째", "다섯째", "여섯째", "일곱째", "여덟째", "아홉째", "열째")
RENDER_JS: Final[Path] = ROOT / "video" / "render.js"
TOPIC_BG_DIR: Final[Path] = ROOT / "web" / "public" / "topic-bg"
CONFIG_DIR: Final[Path] = ROOT / "config"
AUDIO_DIR: Final[Path] = Path.home() / "create_movie" / "audio"
BGM: Final[Path] = AUDIO_DIR / "bgm_wolchul_a.mp3"
# 합성 목표 음량(LUFS)과 BGM 음량(본보기 build.py 와 같다)
LOUDNESS: Final[str] = "loudnorm=I=-16:TP=-1.5:LRA=11"
BGM_VOLUME: Final[float] = 0.07


def _tool(name: str, fallback: str) -> str:
    """외부 명령 경로를 찾는다(PATH 우선, 없으면 Homebrew 경로)."""
    return shutil.which(name) or fallback


def ffmpeg_bin() -> str:
    """ffmpeg 실행 파일 경로."""
    return _tool("ffmpeg", "/opt/homebrew/bin/ffmpeg")


def ffprobe_bin() -> str:
    """ffprobe 실행 파일 경로."""
    return _tool("ffprobe", "/opt/homebrew/bin/ffprobe")


def node_bin() -> str:
    """node 실행 파일 경로."""
    return _tool("node", "node")


def pfx_of(key: str) -> str:
    """음성 파일 접두어(yts_ + 편 키의 - 를 _ 로)."""
    return "yts_" + key.replace("-", "_")


def work_dir(key: str) -> Path:
    """편 작업 폴더(저장소 밖)를 만들고 돌려준다."""
    path = cache_dir() / "video" / key
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_pair(key: str) -> tuple[Episode, Script]:
    """편 자료 묶음과 대본을 읽는다.

    Args:
        key: 편 키.

    Returns:
        (편 자료 묶음, 대본).
    """
    base = cache_dir() / "episodes" / key
    ep_raw: dict[str, Any] = json.loads((base / "episode.json").read_text(encoding="utf-8"))
    sc_raw: dict[str, Any] = json.loads((base / "script.json").read_text(encoding="utf-8"))
    return episode_from_dict(ep_raw), script_from_dict(sc_raw)


def topic_of(key: str) -> tuple[str, str]:
    """편 키의 주제 slug 와 화면 이름(라벨)을 설정에서 찾는다. 없으면 빈 값.

    Args:
        key: 편 키.

    Returns:
        (주제 slug, 주제 라벨).
    """
    episodes: dict[str, Any] = json.loads((CONFIG_DIR / "episodes.json").read_text(encoding="utf-8"))
    slug = str(episodes.get(key, {}).get("topic", ""))
    topics: dict[str, Any] = json.loads((CONFIG_DIR / "topics.json").read_text(encoding="utf-8"))
    label = str(topics.get(slug, {}).get("label", "")) if slug else ""
    return slug, label


def duration_of(path: Path) -> float:
    """미디어 파일 길이(초)를 ffprobe 로 잰다.

    Args:
        path: 음성 · 영상 파일.

    Returns:
        길이(초).
    """
    out = subprocess.run(
        [ffprobe_bin(), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return float(out.strip())


def read_tl(work: Path) -> dict[str, Any]:
    """작업 폴더의 tl.js(window.TL = {...};)를 읽는다.

    Args:
        work: 작업 폴더.

    Returns:
        {"total": 초, "scenes": [...]}.
    """
    text = (work / "tl.js").read_text(encoding="utf-8")
    payload: dict[str, Any] = json.loads(text.split("=", 1)[1].strip().rstrip(";"))
    return payload


def video_titles(ids: list[str]) -> dict[str, str]:
    """저장소 밖 DB 에서 영상 id 의 가장 최근 제목을 읽는다(읽기 전용).

    Args:
        ids: 영상 id 목록.

    Returns:
        영상 id → 제목. DB 가 없거나 못 읽으면 빈 사전.
    """
    db = cache_dir() / "db.sqlite"
    if not ids or not db.exists():
        return {}
    marks = ",".join("?" * len(ids))
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            rows = con.execute(
                f"SELECT video_id, title FROM video_snapshots WHERE video_id IN ({marks}) ORDER BY taken_at",
                ids,
            ).fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return {}
    return {vid: title for vid, title in rows if title}


def apply_fixes(text: str, fixes: dict[str, str]) -> str:
    """낭독 글에 발음 고침을 적용한다(긴 것부터 바꿔 겹침을 피함).

    Args:
        text: 낭독 글.
        fixes: 쓴 글 → 읽을 글.

    Returns:
        고친 낭독 글.
    """
    for src in sorted(fixes, key=len, reverse=True):
        text = text.replace(src, fixes[src])
    return text


def cmd_prep(key: str) -> int:
    """작업 폴더를 만든다: show.html 복사 · data.js · bg.jpg · tts.py.

    Args:
        key: 편 키.

    Returns:
        종료 코드(0).
    """
    ep, script = load_pair(key)
    slug, label = topic_of(key)
    work = work_dir(key)
    if SHOW_SRC.exists():
        shutil.copyfile(SHOW_SRC, work / "show.html")
    else:
        print("경고: video/show.html 이 없어 복사하지 못했다(화면 구현 뒤 다시 실행)")
    ids = [v for ch in ep.channels for v in ch.recent_video_ids]
    # 운영자가 영상에서 뺀 영상(실제 id 라 저장소 밖 작업 폴더에): [{"id": "...", "why": "..."}]
    skip_path = work / "skip_videos.json"
    skip = {str(x["id"]) for x in json.loads(skip_path.read_text(encoding="utf-8"))} if skip_path.exists() else set()
    data = video_data(ep, script, topic_name=label, titles=video_titles(ids), skip=skip)
    # 「· 첫 편」「· 둘째 편」 — config/episodes.json 의 편 순서
    order = list(json.loads((ROOT / "config" / "episodes.json").read_text(encoding="utf-8")))
    if key in order and order.index(key) < len(ORDINALS):
        data["ordinal"] = ORDINALS[order.index(key)] + " 편"
    if slug in THEMES:
        data["theme"] = THEMES[slug]
    # 썸네일 칸 그림 바꾸기(진행자가 안 나오는 대표 그림 — 사용자 12-18): {"3": "영상 id"}
    pick_path = work / "thumb_pick.json"
    if pick_path.exists():
        data["thumb_override"] = {str(k): str(v) for k, v in json.loads(pick_path.read_text(encoding="utf-8")).items()}
    (work / "data.js").write_text(
        "window.EP = " + json.dumps(data, ensure_ascii=False, indent=2) + ";\n", encoding="utf-8"
    )
    # 영상 전용 배경(작업 폴더 bg_video.jpg)이 있으면 그것을, 없으면 사이트 주제 배경을 쓴다
    custom = work / "bg_video.jpg"
    bg = custom if custom.exists() else TOPIC_BG_DIR / f"{slug}.jpg"
    if bg == custom or (slug and bg.exists()):
        shutil.copyfile(bg, work / "bg.jpg")
    else:
        print(f"경고: 주제 배경 없음 ({slug or '주제 미지정'}) — bg.jpg 를 만들지 않았다")
    blocks = make_blocks(ep, script)
    # 발음 고침(낭독만 — 자막 · 화면은 그대로): 작업 폴더 spoken_fix.json {"쓴 글": "읽을 글"}
    fix_path = work / "spoken_fix.json"
    fixes: dict[str, str] = json.loads(fix_path.read_text(encoding="utf-8")) if fix_path.exists() else {}
    narr = {k: apply_fixes(v["n"], fixes) for k, v in blocks.items()}
    (work / "tts.py").write_text(
        f'PFX = "{pfx_of(key)}"\nREF = "CAM1"\n'
        f"N = {json.dumps(narr, ensure_ascii=False, indent=1)}\n",
        encoding="utf-8",
    )
    print(f"prep {key}: {work} · 블록 {len(blocks)}")
    return 0


def cmd_tl(key: str) -> int:
    """블록 음성 길이로 tl.js 를 쓴다. 음성 파일이 없는 블록은 7자/초로 어림한다.

    Args:
        key: 편 키.

    Returns:
        종료 코드(0).
    """
    ep, script = load_pair(key)
    blocks = make_blocks(ep, script)
    order = [k for k in BLOCK_KEYS if k in blocks]
    durations: dict[str, float] = {}
    estimated: list[str] = []
    for k in order:
        mp3 = AUDIO_DIR / f"{pfx_of(key)}_{k}.mp3"
        if mp3.exists():
            durations[k] = duration_of(mp3)
        else:
            durations[k] = estimate_seconds(blocks[k]["n"])
            estimated.append(k)
    plan = timeline(durations, order)
    work = work_dir(key)
    (work / "tl.js").write_text("window.TL = " + json.dumps(plan, ensure_ascii=False) + ";\n", encoding="utf-8")
    est_note = f" · 어림 블록 {estimated}" if estimated else " · 음성 전부 있음"
    print(f"tl {key}: 전체 {plan['total']:.1f}초 · 장면 {len(plan['scenes'])}{est_note}")
    return 0


def cmd_preview(key: str, at: str) -> int:
    """지정한 시각(초, 쉼표 구분)의 화면을 PNG 로 그린다(render.js --frames).

    Args:
        key: 편 키.
        at: 시각 목록 문자열(예: 1,20,40).

    Returns:
        종료 코드(성공 0).
    """
    work = work_dir(key)
    out = work / "preview"
    out.mkdir(exist_ok=True)
    subprocess.run(
        [node_bin(), str(RENDER_JS), str(work / "show.html"), f"{out}/", "--frames", at],
        check=True,
    )
    print(f"preview {out}")
    return 0


def cmd_render(key: str, parts: int) -> int:
    """화면을 구간으로 나눠 나란히 녹화하고 이어 붙인다(video.mp4).

    Args:
        key: 편 키.
        parts: 나눌 조각 수.

    Returns:
        종료 코드(성공 0, 녹화 실패 1).
    """
    work = work_dir(key)
    total = float(read_tl(work)["total"])
    fps = 30
    cuts = [round(total * i / parts * fps) / fps for i in range(parts + 1)]
    procs: list[subprocess.Popen[bytes]] = []
    outs: list[Path] = []
    for i in range(parts):
        out = work / f"part{i}.mp4"
        outs.append(out)
        procs.append(
            subprocess.Popen(
                [
                    node_bin(), str(RENDER_JS), str(work / "show.html"), str(out),
                    "--from", f"{cuts[i]:.4f}", "--to", f"{cuts[i + 1]:.4f}",
                ]
            )
        )
    if any(p.wait() for p in procs):
        print("녹화 실패")
        return 1
    listing = work / "parts.txt"
    listing.write_text("".join(f"file '{p.name}'\n" for p in outs), encoding="utf-8")
    subprocess.run(
        [ffmpeg_bin(), "-nostdin", "-y", "-v", "error", "-f", "concat", "-safe", "0",
         "-i", str(listing), "-c", "copy", str(work / "video.mp4")],
        check=True,
        cwd=work,
    )
    print(f"render {work / 'video.mp4'}")
    return 0


def _mix_audio(work: Path, key: str, scenes: list[dict[str, Any]], total: float) -> Path:
    """블록 음성을 시작 시각에 맞춰 붙이고 BGM 을 낮게 깐 소리 파일을 만든다.

    Args:
        work: 작업 폴더.
        key: 편 키.
        scenes: 장면 목록(speech_start 필요).
        total: 전체 길이(초).

    Returns:
        합성한 소리 파일 경로(m4a).

    Raises:
        FileNotFoundError: 음성 파일이 없는 블록이 있을 때.
    """
    inputs: list[str] = []
    chains: list[str] = []
    labels: list[str] = []
    for i, scene in enumerate(scenes):
        mp3 = AUDIO_DIR / f"{pfx_of(key)}_{scene['key']}.mp3"
        if not mp3.exists():
            raise FileNotFoundError(f"음성 없음: {scene['key']}")
        inputs += ["-i", str(mp3)]
        ms = round(float(scene["speech_start"]) * 1000)
        chains.append(
            f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,adelay={ms}|{ms}[v{i}]"
        )
        labels.append(f"[v{i}]")
    n = len(scenes)
    chains.append("".join(labels) + f"amix=inputs={n}:duration=longest:normalize=0,apad[nar]")  # 끝 자료표 꼬리까지 무음으로 늘림
    bgm_input: list[str] = []
    if BGM.exists():
        bgm_input = ["-stream_loop", "-1", "-i", str(BGM)]
        bgm_idx = n
        chains.append(
            "[nar]asplit=2[n1][n2];"
            f"[{bgm_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={BGM_VOLUME},"
            f"atrim=0:{total:.2f},afade=t=in:d=2,afade=t=out:st={total - 4:.2f}:d=4[bg];"
            "[bg][n2]sidechaincompress=threshold=0.015:ratio=10:attack=20:release=600[duck];"
            f"[n1][duck]amix=inputs=2:duration=first:normalize=0,{LOUDNESS}[a]"
        )
    else:
        chains.append(f"[nar]{LOUDNESS}[a]")
    out = work / "mix.m4a"
    subprocess.run(
        [ffmpeg_bin(), "-nostdin", "-y", "-v", "error", *inputs, *bgm_input,
         "-filter_complex", ";".join(chains), "-map", "[a]", "-c:a", "aac", "-b:a", "160k",
         "-ar", "48000", "-t", f"{total:.2f}", str(out)],
        check=True,
    )
    return out


def cmd_mix(key: str) -> int:
    """내레이션 · BGM 을 합쳐 최종 mp4 와 srt 를 WORK/out/ 에 쓴다.

    Args:
        key: 편 키.

    Returns:
        종료 코드(성공 0, 음성 없음 1).
    """
    ep, script = load_pair(key)
    work = work_dir(key)
    plan = read_tl(work)
    scenes: list[dict[str, Any]] = plan["scenes"]
    total = float(plan["total"])
    try:
        audio = _mix_audio(work, key, scenes, total)
    except FileNotFoundError as exc:
        print(f"mix 중단: {exc}")
        return 1
    out_dir = work / "out"
    out_dir.mkdir(exist_ok=True)
    final = out_dir / f"{key}.mp4"
    subprocess.run(
        [ffmpeg_bin(), "-nostdin", "-y", "-v", "error", "-i", str(work / "video.mp4"), "-i", str(audio),
         "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "copy", "-shortest", str(final)],
        check=True,
    )
    blocks = make_blocks(ep, script)
    (out_dir / f"{key}.srt").write_text(srt(blocks, scenes), encoding="utf-8")
    print(f"mix {final}")
    return 0


def cmd_desc(key: str) -> int:
    """설명란 초안을 WORK/description.md 에 쓴다(챕터 포함).

    Args:
        key: 편 키.

    Returns:
        종료 코드(0).
    """
    ep, _script = load_pair(key)
    work = work_dir(key)
    plan = read_tl(work)
    names = {f"r{ch.rank:02d}": display_name(ch.title) for ch in ep.channels}
    skip_path = work / "skip_videos.json"
    skip = {str(x["id"]) for x in json.loads(skip_path.read_text(encoding="utf-8"))} if skip_path.exists() else set()
    text = description(ep, chapters(plan["scenes"], names), skip)
    (work / "description.md").write_text(text, encoding="utf-8")
    # 유튜브 카드는 스튜디오에서 손으로 넣는다(영상당 최대 5개) — 운영자용 목록
    cards = card_lines(ep, plan["scenes"], names, skip)
    # 카드는 영상당 5개까지 — 상위 5개(5위 → 1위)를 카드로, 나머지는 설명란 링크로(사용자 12-18)
    top = [line for line in cards if int(line.split()[1].removesuffix("위")) <= CARD_MAX]
    rest = [line for line in cards if line not in top]
    (work / "cards.md").write_text(
        "유튜브 카드 — 스튜디오 → 콘텐츠 → 영상 → 편집기 → 카드 → 동영상, 시각에 맞춰 영상 주소 붙여 넣기\n\n"
        f"넣을 카드 {len(top)}개(5위 → 1위)\n" + "\n".join(top) + "\n\n"
        "카드 한도(5개) 밖 — 설명란 「채널별 최신 영상」에만\n" + "\n".join(rest) + "\n",
        encoding="utf-8",
    )
    print(f"desc {work / 'description.md'} · 카드 {len(cards)}줄 {work / 'cards.md'}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """명령줄 인자 정의를 만든다."""
    parser = argparse.ArgumentParser(prog="pipeline.video_build", description="TOP10 영상 조립")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("prep", "tl", "render", "mix", "desc", "preview"):
        p = sub.add_parser(name)
        p.add_argument("--episode", required=True, help="편 키(예: hiking-longform)")
        if name == "preview":
            p.add_argument("--at", required=True, help="시각(초), 쉼표 구분 — 예: 1,20,40")
        if name == "render":
            p.add_argument("--parts", type=int, default=4, help="나눠 녹화할 조각 수")
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI 진입점.

    Args:
        argv: 인자 목록(없으면 sys.argv).

    Returns:
        종료 코드.
    """
    args = build_parser().parse_args(argv)
    key = str(args.episode)
    if args.cmd == "prep":
        return cmd_prep(key)
    if args.cmd == "tl":
        return cmd_tl(key)
    if args.cmd == "preview":
        return cmd_preview(key, str(args.at))
    if args.cmd == "render":
        return cmd_render(key, int(args.parts))
    if args.cmd == "mix":
        return cmd_mix(key)
    return cmd_desc(key)


if __name__ == "__main__":
    sys.exit(main())
