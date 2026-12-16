"""ego-browser 로 채널 정보 화면을 읽어 ChannelAbout 모양으로 바꾼다."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from pipeline.ego.search import EgoError, run_ego_script
from pipeline.ego.textnum import parse_count, strip_contacts
from pipeline.models import ChannelAbout

CHANNEL_TASK_NAME = "유튜브 채널 정보 읽기"
ABOUT_WAIT_TIMEOUT_MS = 10000
_DESCRIPTION_STOPS = ("링크", "추가 정보")

_SCRIPT_TEMPLATE = """\
const { writeFile } = await import("node:fs/promises");
const task = await createTaskSpace(__TASK__);
const page = task.page("p1");
await page.goto(__URL__);
try {
  await page.waitForFunction(
    () => !!document.querySelector("ytd-about-channel-renderer"),
    undefined,
    { timeout: __WAIT__ }
  );
} catch (e) {}
const result = await page.evaluate(() => {
  const canon = document.querySelector("link[rel=canonical]");
  const about = document.querySelector("ytd-about-channel-renderer");
  return {
    canonical: canon ? canon.href : "",
    title: document.title,
    about: about ? about.innerText : "",
  };
});
await writeFile(__OUT__, JSON.stringify(result, null, 1), "utf8");
await task.finish({ keep: [] });
"""


def _about_url(channel_ref: str) -> str:
    """채널 번호(UC…) 또는 핸들(@…)을 정보 화면 주소로 바꾼다."""
    ref = channel_ref.strip()
    if ref.startswith("UC"):
        return f"https://www.youtube.com/channel/{ref}/about"
    if ref.startswith(("@", "/@")):
        return f"https://www.youtube.com/{ref.lstrip('/')}/about"
    raise ValueError(f"채널 참조 형식이 아니다: {channel_ref}")


def build_script(channel_ref: str, out_path: Path) -> str:
    """채널 정보 화면을 읽어 out_path 에 쓰는 ego-browser 스크립트를 만든다.

    Args:
        channel_ref: "UC…" 채널 번호 또는 "@handle" · "/@handle".
        out_path: 결과 JSON 을 쓸 절대 경로.

    Returns:
        스크립트 본문.

    Raises:
        ValueError: 알 수 없는 채널 참조 형식.
    """
    replacements = {
        "__TASK__": json.dumps(CHANNEL_TASK_NAME, ensure_ascii=False),
        "__URL__": json.dumps(_about_url(channel_ref), ensure_ascii=False),
        "__WAIT__": str(ABOUT_WAIT_TIMEOUT_MS),
        "__OUT__": json.dumps(str(out_path), ensure_ascii=False),
    }
    return re.sub(r"__[A-Z_]+__", lambda m: replacements[m.group(0)], _SCRIPT_TEMPLATE)


def _description(about: str) -> str:
    """'설명' 다음부터 '링크' · '추가 정보' 앞까지를 연락처를 지우고 돌려준다."""
    lines = [line.strip() for line in about.splitlines() if line.strip()]
    if "설명" not in lines:
        return ""
    body: list[str] = []
    for line in lines[lines.index("설명") + 1 :]:
        if line in _DESCRIPTION_STOPS:
            break
        body.append(line)
    return strip_contacts("\n".join(body)).strip()


def _last_count(label: str, about: str) -> int | None:
    """'구독자 28.5만명' 같은 표기의 마지막 값을 정수로 바꾼다(통계는 소개 글 뒤에 온다)."""
    found = re.findall(label + r"\s*(\d[\d.,]*\s*[만천억]?)", about)
    return parse_count(found[-1]) if found else None


def parse_about(data: dict[str, Any]) -> ChannelAbout:
    """채널 정보 화면 자료를 ChannelAbout 으로 바꾼다(순수 함수).

    Args:
        data: build_script 가 쓴 결과 JSON.

    Returns:
        채널 정보. 연락처는 소개 글에서 지운 뒤 담는다.

    Raises:
        ValueError: canonical 에서 채널 번호(UC…)를 찾지 못한 경우.
    """
    canonical = str(data.get("canonical") or "")
    id_match = re.search(r"(UC[\w-]+)/?$", canonical)
    if id_match is None:
        raise ValueError("canonical 에서 채널 번호(UC…)를 찾지 못했다")
    about = str(data.get("about") or "")

    handle_match = re.search(r"www\.youtube\.com/(@[^\s/]+)", about)
    joined_match = re.search(r"가입일:\s*(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.", about)
    joined = ""
    if joined_match:
        year, month, day = joined_match.groups()
        joined = f"{year}-{int(month):02d}-{int(day):02d}"

    return ChannelAbout(
        channel_id=id_match.group(1),
        title=str(data.get("title") or "").removesuffix(" - YouTube").strip(),
        handle=handle_match.group(1) if handle_match else "",
        description=_description(about),
        subscribers=_last_count("구독자", about),
        video_count=_last_count("동영상", about),
        view_count=_last_count("조회수", about),
        joined=joined,
    )


def read_about(channel_ref: str, out_path: Path) -> ChannelAbout:
    """채널 정보 화면을 브라우저로 읽어 ChannelAbout 으로 돌려준다.

    Args:
        channel_ref: "UC…" 또는 "@handle".
        out_path: 결과 JSON 을 둘 절대 경로.

    Returns:
        채널 정보.

    Raises:
        EgoError: 실행 실패 · 결과 파일 오류 · 채널 번호를 못 읽은 경우.
    """
    data = run_ego_script(build_script(channel_ref, out_path), out_path)
    try:
        return parse_about(data)
    except (ValueError, TypeError) as exc:
        raise EgoError(f"채널 정보를 해석할 수 없다: {exc}") from exc
