"""AI 생성 의심 채널 점검 (D56) — 썸네일 묶음 그림 · 제목 · 설명 · 업로드 빈도 신호.

채널마다 최근 긴 영상 썸네일 8장을 한 줄로 묶은 그림(시트)을 만들어 사람 또는 Claude 가
눈으로 판단하게 하고, 제작 표기 낱말 · 하루 업로드 수를 신호로 함께 낸다.
판정은 하지 않는다. 플래그는 검토 순서를 정하는 용도다(D55 — 제외는 사용자 동의 뒤).

DB 는 읽기 전용으로만 연다. 썸네일 · 그림은 저장소 밖 ``CACHE/ai_check/<run_key>/`` 에 둔다.
ffmpeg 와 썸네일 가져오기는 주입받아 테스트에서 가짜로 바꾼다.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import sqlite3
import ssl
import subprocess
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from pipeline.models import VideoStats
from pipeline.paths import cache_dir

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
WORDS_PATH = PROJECT_ROOT / "config" / "ai_disclosure_words.json"
EPISODES_PATH = PROJECT_ROOT / "config" / "episodes.json"
LONG_MIN_SEC = 180  # 이 길이를 넘어야 긴 영상
THUMB_COUNT = 8  # 한 줄의 썸네일 수
ROWS_PER_SHEET = 6  # 시트 한 장의 줄 수
THUMB_W = 240  # 시트 안 썸네일 가로
THUMB_H = 136  # 시트 안 썸네일 세로
ROW_GAP = 10  # 줄 사이 흰 띠 높이
THUMB_URL = "https://i.ytimg.com/vi/{video_id}/mqdefault.jpg"
USER_AGENT = "channel-radar/0.1"
CERT_PATH = "/etc/ssl/cert.pem"
GRAY = "0x808080"
THUMB_TIMEOUT = 15
WINDOW_DAYS = 30  # 업로드 빈도 기준 창
SPAN_LIMIT_DAYS = 7.5  # 15편이 이 기간 안에 몰리면 span 추정을 쓴다
SPAN_SAMPLE = 15  # span 추정에 쓰는 최신 편 수
DISCLOSURE_LIMIT = 0.3
MASS_UPLOAD_PER_DAY = 2.0

Runner = Callable[[list[str]], None]
Fetcher = Callable[[str], bytes | None]


@dataclass(frozen=True)
class ChannelSignal:
    """채널 하나의 점검 신호."""

    channel_id: str
    title: str
    video_ids: list[str]  # 최근 긴 영상(최대 8편) 순서
    titles: list[str]
    disclosure_ratio: float
    description_disclosed: bool
    uploads_per_day: float
    flags: list[str]


def load_words(production_only: bool) -> list[str]:
    """제작 표기 낱말 목록을 읽는다.

    Args:
        production_only: True 면 AI 활용 주제용 좁은 목록(production_only)을 준다.

    Returns:
        낱말 목록.
    """
    data = json.loads(WORDS_PATH.read_text(encoding="utf-8"))
    key = "production_only" if production_only else "words"
    return [str(w) for w in data[key]]


def is_long(video: VideoStats) -> bool:
    """긴 영상인지 본다(180초 초과, 진행 중 라이브 아님)."""
    return video.duration_sec > LONG_MIN_SEC and not video.is_live


def recent_long_videos(rows: Sequence[VideoStats], n: int = THUMB_COUNT) -> list[VideoStats]:
    """긴 영상 가운데 공개일이 가장 최근인 n편을 돌려준다.

    Args:
        rows: 영상마다 최신 스냅샷 한 줄씩인 목록.
        n: 가져올 편 수.

    Returns:
        공개일 내림차순 긴 영상 목록(최대 n편).
    """
    longs = [v for v in rows if is_long(v)]
    longs.sort(key=lambda v: v.published_at, reverse=True)
    return longs[:n]


def _has_word(text: str, words: Sequence[str]) -> bool:
    """글에 낱말이 하나라도 들어 있는지(대소문자 무시)."""
    folded = text.casefold()
    return any(w.casefold() in folded for w in words)


def disclosure_ratio(texts: Sequence[str], words: Sequence[str]) -> float:
    """제목 가운데 제작 표기 낱말이 든 비율.

    Args:
        texts: 긴 영상 제목 목록.
        words: 제작 표기 낱말 목록.

    Returns:
        0.0 ~ 1.0. 제목이 없으면 0.0.
    """
    if not texts:
        return 0.0
    hit = sum(1 for t in texts if _has_word(t, words))
    return hit / len(texts)


def description_disclosed(description: str, words: Sequence[str]) -> bool:
    """채널 소개 글에 제작 표기 낱말이 있는지."""
    return _has_word(description, words)


def _parse_utc(text: str) -> datetime:
    """ISO 8601 UTC 문자열을 datetime 으로 바꾼다(끝의 Z 허용)."""
    return datetime.fromisoformat(text).astimezone(UTC)


def uploads_per_day(published_list: Sequence[str], now_iso: str) -> float:
    """하루 업로드 편수 추정.

    최근 30일 긴 영상 편수 ÷ 30 과, 최신 15편이 7.5일 안에 몰린 경우의 15 ÷ 기간을
    비교해 큰 값을 쓴다. DB 는 최신 15편만 남기므로 두 번째 추정이 필요하다.

    Args:
        published_list: 저장된 긴 영상의 공개 시각 목록.
        now_iso: 집계 시각 ISO 8601.

    Returns:
        하루 업로드 편수(추정).
    """
    now = _parse_utc(now_iso)
    times = sorted((_parse_utc(p) for p in published_list), reverse=True)
    window_start = now - timedelta(days=WINDOW_DAYS)
    recent = sum(1 for t in times if window_start <= t <= now)
    estimate = recent / WINDOW_DAYS
    if len(times) >= SPAN_SAMPLE:
        span_days = (times[0] - times[SPAN_SAMPLE - 1]).total_seconds() / 86400
        if 0 < span_days <= SPAN_LIMIT_DAYS:
            estimate = max(estimate, SPAN_SAMPLE / span_days)
    return estimate


def channel_flags(ratio: float, desc_disclosed: bool, per_day: float) -> list[str]:
    """신호 값에서 검토 플래그를 붙인다.

    Args:
        ratio: 제목 제작 표기 비율.
        desc_disclosed: 소개 글 제작 표기 여부.
        per_day: 하루 업로드 편수 추정.

    Returns:
        disclosure · description · mass_upload 가운데 해당하는 것.
    """
    flags: list[str] = []
    if ratio >= DISCLOSURE_LIMIT:
        flags.append("disclosure")
    if desc_disclosed:
        flags.append("description")
    if per_day >= MASS_UPLOAD_PER_DAY:
        flags.append("mass_upload")
    return flags


def thumb_url(video_id: str) -> str:
    """영상 썸네일(320×180) 주소."""
    return THUMB_URL.format(video_id=video_id)


def http_thumb_fetch(url: str) -> bytes | None:
    """썸네일 한 장을 받는다. 404 나 네트워크 오류면 None.

    Args:
        url: 썸네일 주소.

    Returns:
        이미지 바이트, 받지 못하면 None.
    """
    cafile = CERT_PATH if os.path.exists(CERT_PATH) else None
    ctx = ssl.create_default_context(cafile=cafile)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=THUMB_TIMEOUT, context=ctx) as resp:
            data: bytes = resp.read()
            return data
    except (urllib.error.URLError, TimeoutError):
        return None


def make_gray(path: pathlib.Path, runner: Runner) -> pathlib.Path:
    """회색 자리표시 썸네일을 ffmpeg 색 소스로 만든다(있으면 그대로 둔다)."""
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    runner(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={GRAY}:s=320x180",
            "-frames:v",
            "1",
            str(path),
        ]
    )
    return path


def fetch_channel_thumbs(
    video_ids: Sequence[str], dest: pathlib.Path, fetcher: Fetcher, gray: pathlib.Path
) -> list[pathlib.Path]:
    """채널 썸네일 8칸을 채운다. 받은 것은 ``dest/<n>.jpg`` 에 저장하고, 없는 칸은 회색으로 둔다.

    이미 받은 파일은 다시 받지 않는다.

    Args:
        video_ids: 최근 긴 영상 id 목록(최대 8개).
        dest: 채널 썸네일 폴더.
        fetcher: 주소를 받아 바이트를 돌려주는 함수(실패 시 None).
        gray: 회색 자리표시 파일 경로.

    Returns:
        정확히 8개의 파일 경로. 빈 칸은 gray 경로.
    """
    dest.mkdir(parents=True, exist_ok=True)
    paths: list[pathlib.Path] = []
    for i in range(THUMB_COUNT):
        if i >= len(video_ids):
            paths.append(gray)
            continue
        target = dest / f"{i + 1}.jpg"
        if not target.exists():
            data = fetcher(thumb_url(video_ids[i]))
            if data is None:
                paths.append(gray)
                continue
            target.write_bytes(data)
        paths.append(target)
    return paths


def sheet_name(row: int) -> str:
    """전체 줄 번호(1부터)가 들어 있는 시트 파일 이름."""
    return f"sheet_{(row - 1) // ROWS_PER_SHEET + 1:02d}.jpg"


def sheet_command(
    out: pathlib.Path, rows: Sequence[tuple[int, Sequence[pathlib.Path]]]
) -> list[str]:
    """시트 한 장을 만드는 ffmpeg 인자 목록(셸을 거치지 않는다).

    줄마다 썸네일 8장을 가로로 잇고, 맨 앞에 흰 번호 칸을 붙인다. 줄들을 세로로 쌓는다.

    Args:
        out: 출력 JPG 경로.
        rows: (전체 줄 번호, 썸네일 경로 8개) 목록.

    Returns:
        ffmpeg 인자 목록.
    """
    inputs: list[str] = []
    parts: list[str] = []
    row_labels: list[str] = []
    idx = 0
    for r, (row_no, thumbs) in enumerate(rows):
        thumb_labels: list[str] = []
        for k, path in enumerate(thumbs):
            inputs += ["-i", str(path)]
            label = f"t{r}_{k}"
            parts.append(
                # 짝수 크기로 바로 맞춘다(홀수 높이는 반올림돼 pad 가 실패했다)
                f"[{idx}:v]scale={THUMB_W}:{THUMB_H},setsar=1,format=yuvj420p[{label}]"
            )
            thumb_labels.append(f"[{label}]")
            idx += 1
        parts.append(f"{''.join(thumb_labels)}hstack=inputs={len(thumbs)}[h{r}]")
        # 이 맥의 ffmpeg 에는 drawtext 가 없어 줄 번호 글자 대신 흰 띠로 줄을 나눈다(줄 순서 = index.json 순서)
        parts.append(f"[h{r}]pad=iw:ih+{ROW_GAP}:0:0:white[row{r}]")
        row_labels.append(f"[row{r}]")
    if len(rows) == 1:
        parts.append("[row0]null[out]")
    else:
        parts.append(f"{''.join(row_labels)}vstack=inputs={len(rows)}[out]")
    return [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        *inputs,
        "-filter_complex",
        ";".join(parts),
        "-map",
        "[out]",
        "-frames:v",
        "1",
        "-q:v",
        "4",
        str(out),
    ]


def default_runner(args: list[str]) -> None:
    """ffmpeg 를 실행한다(실패하면 예외)."""
    subprocess.run(args, check=True, capture_output=True, text=True)


def open_readonly(path: pathlib.Path) -> sqlite3.Connection:
    """DB 를 읽기 전용으로 연다(스키마 · 값을 바꾸지 않는다)."""
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def read_channel_info(conn: sqlite3.Connection, channel_id: str) -> tuple[str, str] | None:
    """채널의 (제목, 소개 글). 없으면 None."""
    row = conn.execute(
        "SELECT title, description FROM channels WHERE channel_id = ?", (channel_id,)
    ).fetchone()
    return None if row is None else (str(row[0]), str(row[1]))


def read_channel_videos(conn: sqlite3.Connection, channel_id: str) -> list[VideoStats]:
    """채널 영상마다 가장 최근 스냅샷 한 줄씩(공개일 내림차순)."""
    rows = conn.execute(
        "SELECT v.video_id, v.channel_id, v.title, v.published_at, v.duration_sec, v.views, "
        "v.likes, v.comments, v.is_live, v.was_stream FROM video_snapshots v "
        "WHERE v.channel_id = ? AND v.taken_at = "
        "(SELECT MAX(w.taken_at) FROM video_snapshots w WHERE w.video_id = v.video_id) "
        "ORDER BY v.published_at DESC",
        (channel_id,),
    ).fetchall()
    return [
        VideoStats(
            video_id=str(r[0]),
            channel_id=str(r[1]),
            title=str(r[2]),
            published_at=str(r[3]),
            duration_sec=int(r[4]),
            views=int(r[5]),
            likes=None if r[6] is None else int(r[6]),
            comments=None if r[7] is None else int(r[7]),
            is_live=bool(r[8]),
            was_stream=bool(r[9]),
        )
        for r in rows
    ]


def build_signal(
    conn: sqlite3.Connection,
    channel_id: str,
    fallback_title: str,
    words: Sequence[str],
    now_iso: str,
) -> ChannelSignal:
    """채널 하나의 신호를 모은다."""
    info = read_channel_info(conn, channel_id)
    title = info[0] if info else fallback_title
    desc = info[1] if info else ""
    videos = read_channel_videos(conn, channel_id)
    longs_all = [v for v in videos if is_long(v)]
    recent = recent_long_videos(videos)
    titles = [v.title for v in recent]
    ratio = disclosure_ratio(titles, words)
    desc_flag = description_disclosed(desc, words)
    per_day = uploads_per_day([v.published_at for v in longs_all], now_iso)
    return ChannelSignal(
        channel_id=channel_id,
        title=title,
        video_ids=[v.video_id for v in recent],
        titles=titles,
        disclosure_ratio=ratio,
        description_disclosed=desc_flag,
        uploads_per_day=per_day,
        flags=channel_flags(ratio, desc_flag, per_day),
    )


def _entry(signal: ChannelSignal, row: int, sheet: str | None) -> dict[str, Any]:
    """index.json 한 줄."""
    return {
        "sheet": sheet,
        "row": row,
        "channel_id": signal.channel_id,
        "title": signal.title,
        "video_count": len(signal.titles),
        "disclosure_ratio": round(signal.disclosure_ratio, 3),
        "description_disclosed": signal.description_disclosed,
        "uploads_per_day": round(signal.uploads_per_day, 3),
        "flags": signal.flags,
        "titles": signal.titles,
    }


def render_summary(entries: Sequence[dict[str, Any]]) -> str:
    """summary.md 본문: 채널 한 줄씩."""
    lines = ["# AI 생성 의심 점검 요약", ""]
    for e in entries:
        where = f"{e['sheet']} · 행 {e['row']}" if e["sheet"] else f"행 {e['row']}"
        flags = ", ".join(e["flags"]) if e["flags"] else "-"
        lines.append(f"- {where} · {e['title']} · 플래그: {flags}")
    return "\n".join(lines) + "\n"


def run_check(
    *,
    run_key: str,
    channel_ids: Sequence[str],
    titles: dict[str, str],
    words: Sequence[str],
    now_iso: str,
    db_path: pathlib.Path,
    out_root: pathlib.Path,
    thumbs: bool,
    fetcher: Fetcher,
    runner: Runner,
) -> pathlib.Path:
    """점검을 돌려 index.json · summary.md (그리고 썸네일 시트)를 쓴다.

    Args:
        run_key: 실행 이름(편 키 또는 사용자 지정).
        channel_ids: 점검할 채널 id 목록(순서 = 줄 번호).
        titles: 채널 id → 제목(DB 에 없을 때 쓴다).
        words: 제작 표기 낱말 목록.
        now_iso: 집계 시각.
        db_path: 읽을 DB 경로(읽기 전용).
        out_root: 저장소 밖 자료 폴더(CACHE).
        thumbs: False 면 썸네일 · 시트를 만들지 않는다.
        fetcher: 썸네일 가져오기.
        runner: ffmpeg 실행기.

    Returns:
        실행 폴더 경로.
    """
    run_dir = out_root / "ai_check" / run_key
    run_dir.mkdir(parents=True, exist_ok=True)
    conn = open_readonly(db_path)
    try:
        signals = [
            build_signal(conn, cid, titles.get(cid, cid), words, now_iso) for cid in channel_ids
        ]
    finally:
        conn.close()

    sheets: list[str | None] = [None] * len(signals)
    if thumbs:
        thumb_root = run_dir / "thumbs"
        gray = make_gray(thumb_root / "gray.jpg", runner)
        sheet_rows: dict[str, list[tuple[int, list[pathlib.Path]]]] = {}
        for i, sig in enumerate(signals):
            row = i + 1
            paths = fetch_channel_thumbs(sig.video_ids, thumb_root / sig.channel_id, fetcher, gray)
            name = sheet_name(row)
            sheets[i] = name
            sheet_rows.setdefault(name, []).append((row, paths))
        for name, rows in sheet_rows.items():
            runner(sheet_command(run_dir / name, rows))

    entries = [_entry(sig, i + 1, sheets[i]) for i, sig in enumerate(signals)]
    (run_dir / "index.json").write_text(
        json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (run_dir / "summary.md").write_text(render_summary(entries), encoding="utf-8")
    return run_dir


def _episode_channels(
    episode_key: str, include_reserve: bool
) -> tuple[list[str], dict[str, str], str]:
    """편 자료에서 채널 id 목록 · 제목 · 편 주제를 읽는다."""
    from pipeline.schema_io import episode_from_dict

    conf = json.loads(EPISODES_PATH.read_text(encoding="utf-8"))
    if episode_key not in conf:
        raise SystemExit(f"config/episodes.json 에 없는 편: {episode_key}")
    path = cache_dir() / "episodes" / episode_key / "episode.json"
    if not path.is_file():
        raise SystemExit(f"편 자료가 없다: {path}")
    ep = episode_from_dict(json.loads(path.read_text(encoding="utf-8")))
    rows = list(ep.channels) + (list(ep.reserve) if include_reserve else [])
    ids = [c.channel_id for c in rows]
    titles = {c.channel_id: c.title for c in rows}
    return ids, titles, str(conf[episode_key]["topic"])


def main(argv: list[str] | None = None) -> int:
    """CLI 진입점.

    Args:
        argv: 인자 목록(None 이면 sys.argv).

    Returns:
        종료 코드.
    """
    parser = argparse.ArgumentParser(description="AI 생성 의심 채널 점검 (D56)")
    parser.add_argument("--episode", help="편 키(config/episodes.json)")
    parser.add_argument("--include-reserve", action="store_true", help="예비 채널도 넣는다")
    parser.add_argument("--channels", help="쉼표로 나눈 채널 id 목록")
    parser.add_argument("--run-key", help="실행 이름(--channels 와 함께 필수)")
    parser.add_argument(
        "--topic-key-for-words", help="낱말 목록을 정할 주제(ai-tools 면 production_only)"
    )
    parser.add_argument("--no-thumbs", action="store_true", help="썸네일·시트 없이 신호만")
    args = parser.parse_args(argv)

    titles: dict[str, str] = {}
    if args.episode:
        ids, titles, topic = _episode_channels(args.episode, args.include_reserve)
        run_key = args.run_key or args.episode
        topic = args.topic_key_for_words or topic
    elif args.channels:
        if not args.run_key:
            parser.error("--channels 에는 --run-key 가 필요하다")
        ids = [c.strip() for c in args.channels.split(",") if c.strip()]
        run_key = args.run_key
        topic = args.topic_key_for_words or ""
    else:
        parser.error("--episode 또는 --channels 가 필요하다")
        return 2

    cache = cache_dir()
    now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    run_dir = run_check(
        run_key=run_key,
        channel_ids=ids,
        titles=titles,
        words=load_words(production_only=topic == "ai-tools"),
        now_iso=now_iso,
        db_path=cache / "db.sqlite",
        out_root=cache,
        thumbs=not args.no_thumbs,
        fetcher=http_thumb_fetch,
        runner=default_runner,
    )
    data = json.loads((run_dir / "index.json").read_text(encoding="utf-8"))
    counts: dict[str, int] = {}
    for e in data:
        for f in e["flags"]:
            counts[f] = counts.get(f, 0) + 1
    print(f"채널 {len(data)}곳 · 결과 폴더: {run_dir}")
    for flag in ("disclosure", "description", "mass_upload"):
        print(f"  {flag}: {counts.get(flag, 0)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
