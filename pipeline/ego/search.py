"""ego-browser 로 유튜브 검색 결과 화면을 사람 속도로 읽어 자료 모양으로 바꾼다."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from pipeline.ego.textnum import parse_count
from pipeline.models import ChannelCard, VideoHit

EGO_TIMEOUT_SECONDS = 120
TASK_NAME = "유튜브 검색 화면 읽기"
SEARCH_URL = "https://www.youtube.com/results?search_query="
FIRST_WAIT_TIMEOUT_MS = 15000
SCROLL_WAIT_TIMEOUT_MS = 5000
SCROLL_PIXELS = 2500
CHANNEL_TEXT_LIMIT = 200

# 유튜브 `sp=` 값(실측). 빈 문자열이면 sp 파라미터를 붙이지 않는다.
FILTERS: dict[str, str] = {
    "none": "",
    "week": "EgQIAxAB",
    "month_views": "CAMSBAgEEAE%3D",
    "channel": "EgIQAg%3D%3D",
}

_SCRIPT_TEMPLATE = """\
const { writeFile } = await import("node:fs/promises");
const task = await createTaskSpace(__TASK__);
const page = task.page("p1");
const query = __QUERY__;
const spPart = __SP__;
const CARD_SELECTOR = "ytd-video-renderer, ytd-channel-renderer";
await page.goto("__SEARCH_URL__" + encodeURIComponent(query) + spPart);
try {
  await page.waitForFunction(
    (sel) => document.querySelectorAll(sel).length > 0,
    CARD_SELECTOR,
    { timeout: __FIRST_WAIT__ }
  );
} catch (e) {}
for (let i = 0; i < __SCROLLS__; i++) {
  const before = await page.evaluate(
    (sel) => document.querySelectorAll(sel).length, CARD_SELECTOR);
  await page.mouse.wheel(0, __SCROLL_PIXELS__);
  try {
    await page.waitForFunction(
      (arg) => document.querySelectorAll(arg.sel).length > arg.n,
      { sel: CARD_SELECTOR, n: before },
      { timeout: __SCROLL_WAIT__ }
    );
  } catch (e) {}
  await new Promise((r) => setTimeout(r, 800 + Math.floor(Math.random() * 800)));
}
const result = await page.evaluate(() => {
  const vids = [...document.querySelectorAll("ytd-video-renderer")].map((v) => {
    const a = v.querySelector("a#video-title");
    const ch = v.querySelector("ytd-channel-name a");
    return {
      href: a ? a.getAttribute("href") : null,
      title: a ? a.getAttribute("title") : null,
      channel: ch ? ch.innerText.trim() : "",
      channelHref: ch ? ch.getAttribute("href") : null,
      meta: [...v.querySelectorAll("#metadata-line span")].map((s) => s.innerText.trim()),
    };
  });
  const chans = [...document.querySelectorAll("ytd-channel-renderer")].map((c) => {
    const a = c.querySelector("a#main-link");
    return {
      href: a ? a.getAttribute("href") : null,
      text: c.innerText.replace(/\\s+/g, " ").trim().slice(0, __CHANNEL_LIMIT__),
    };
  });
  return { vids, chans };
});
await writeFile(__OUT__, JSON.stringify({ q: query, fn: __FN__, vids: result.vids,
  chans: result.chans }, null, 1), "utf8");
await task.finish({ keep: [] });
"""


class EgoError(RuntimeError):
    """ego-browser 실행이 실패했을 때 발생한다."""


def build_script(query: str, filter_name: str, out_path: Path, scrolls: int = 3) -> str:
    """유튜브 검색 화면을 읽어 out_path 에 쓰는 ego-browser 스크립트를 만든다.

    Args:
        query: 검색어(따옴표 · 줄바꿈 가능 — JSON 문자열 리터럴로 넣는다).
        filter_name: FILTERS 의 키.
        out_path: 결과 JSON 을 쓸 절대 경로.
        scrolls: 아래로 내리는 횟수.

    Returns:
        스크립트 본문.

    Raises:
        ValueError: 알 수 없는 필터 이름.
    """
    if filter_name not in FILTERS:
        raise ValueError(f"알 수 없는 필터: {filter_name}")
    sp = FILTERS[filter_name]
    sp_part = f"&sp={sp}" if sp else ""
    replacements = {
        "__TASK__": json.dumps(TASK_NAME, ensure_ascii=False),
        "__QUERY__": json.dumps(query, ensure_ascii=False),
        "__SP__": json.dumps(sp_part, ensure_ascii=False),
        "__SEARCH_URL__": SEARCH_URL,
        "__FIRST_WAIT__": str(FIRST_WAIT_TIMEOUT_MS),
        "__SCROLLS__": str(scrolls),
        "__SCROLL_PIXELS__": str(SCROLL_PIXELS),
        "__SCROLL_WAIT__": str(SCROLL_WAIT_TIMEOUT_MS),
        "__CHANNEL_LIMIT__": str(CHANNEL_TEXT_LIMIT),
        "__OUT__": json.dumps(str(out_path), ensure_ascii=False),
        "__FN__": json.dumps(filter_name, ensure_ascii=False),
    }
    # 한 번에 바꿔 사용자 검색어 안의 문자열이 다른 자리표시로 다시 바뀌지 않게 한다.
    return re.sub(r"__[A-Z_]+__", lambda m: replacements[m.group(0)], _SCRIPT_TEMPLATE)


def run_ego_script(script: str, out_path: Path) -> dict[str, Any]:
    """ego-browser 로 스크립트를 실행하고 out_path 의 JSON 을 읽는다.

    Args:
        script: ego-browser nodejs 에 stdin 으로 넘길 본문.
        out_path: 스크립트가 결과를 쓰는 절대 경로.

    Returns:
        결과 JSON 의 최상위 dict.

    Raises:
        EgoError: 실행 실패 · 종료 코드 오류 · 파일 없음 · JSON 오류.
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.unlink(missing_ok=True)
    try:
        proc = subprocess.run(
            ["ego-browser", "nodejs"],
            input=script,
            text=True,
            capture_output=True,
            check=False,
            timeout=EGO_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise EgoError(f"ego-browser 실행 실패: {exc}") from exc
    if proc.returncode != 0:
        raise EgoError(f"ego-browser 종료 코드 {proc.returncode}")
    if not out_path.exists():
        raise EgoError("결과 파일이 생기지 않았다")
    try:
        data = json.loads(out_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EgoError(f"결과 파일을 읽을 수 없다: {exc}") from exc
    if not isinstance(data, dict):
        raise EgoError("결과 파일 최상위가 객체가 아니다")
    return data


def _video_id(href: str) -> str:
    """/watch?v=ID 형태의 href 에서 영상 번호를 꺼낸다."""
    values = parse_qs(urlsplit(href).query).get("v")
    return values[0] if values else ""


def parse_result(data: dict[str, Any]) -> tuple[list[VideoHit], list[ChannelCard]]:
    """화면 자료를 영상 · 채널 자료 모양으로 바꾼다(순수 함수).

    Args:
        data: build_script 가 쓴 결과 JSON.

    Returns:
        (영상 목록, 채널 목록). 쇼츠 · 같은 영상 · 같은 채널 중복은 뺀다.
    """
    query = str(data.get("q", ""))
    filter_name = str(data.get("fn", ""))

    videos: list[VideoHit] = []
    seen_videos: set[str] = set()
    for raw in data.get("vids") or []:
        href = str(raw.get("href") or "")
        if not href or "/shorts/" in href:
            continue
        video_id = _video_id(href)
        if not video_id or video_id in seen_videos:
            continue
        seen_videos.add(video_id)
        meta = [str(item) for item in raw.get("meta") or []]
        videos.append(
            VideoHit(
                video_id=video_id,
                title=str(raw.get("title") or ""),
                channel_name=str(raw.get("channel") or ""),
                channel_href=str(raw.get("channelHref") or ""),
                views=parse_count(meta[0]) if meta else None,
                age_text=meta[1] if len(meta) > 1 else "",
                query=query,
                filter_name=filter_name,
            )
        )

    channels: list[ChannelCard] = []
    seen_channels: set[str] = set()
    for raw in data.get("chans") or []:
        href = str(raw.get("href") or "")
        if not href or href in seen_channels:
            continue
        seen_channels.add(href)
        text = str(raw.get("text") or "")
        name = text.split(" @", 1)[0].strip()
        sub_match = re.search(r"구독자\s*(\d[\d.,]*\s*[만천억]?)", text)
        channels.append(
            ChannelCard(
                channel_href=href,
                name=name,
                subscribers=parse_count(sub_match.group(1)) if sub_match else None,
                query=query,
            )
        )
    return videos, channels


def search(
    query: str, filter_name: str, out_path: Path, scrolls: int = 3
) -> tuple[list[VideoHit], list[ChannelCard]]:
    """유튜브 검색 결과를 브라우저로 읽어 자료 모양으로 돌려준다.

    Args:
        query: 검색어.
        filter_name: FILTERS 의 키.
        out_path: 결과 JSON 을 둘 절대 경로.
        scrolls: 아래로 내리는 횟수.

    Returns:
        (영상 목록, 채널 목록).

    Raises:
        EgoError: 실행 실패 · 종료 코드 오류 · 파일 없음 · 영상과 채널이 모두 0건.
    """
    data = run_ego_script(build_script(query, filter_name, out_path, scrolls), out_path)
    videos, channels = parse_result(data)
    if not videos and not channels:
        out_path.unlink(missing_ok=True)
        raise EgoError("검색 결과 영상과 채널이 모두 0개다(권한 · 로그인 창 가능성)")
    return videos, channels
