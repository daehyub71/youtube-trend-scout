"""구글 트렌드 화면을 ego-browser 로 읽어 자료 모양(TrendsPage)으로 바꾼다."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from pipeline.ego.runner import run_ego_script

TASK_NAME = "구글 트렌드 화면 읽기"
LEGACY_BASE = "https://trends.google.co.kr/trends/explore?date=today%203-m&geo=KR&gprop=youtube&hl=ko&q="
NEW_BASE = "https://trends.google.co.kr/explore?q="
NEW_SUFFIX = "&geo=KR&date=today%203-m&gprop=youtube&hl=ko"
LEGACY_MARK = "시간 흐름에 따른 관심도 변화"
LEGACY_WAIT_MS = 6000
NEW_READY_TIMEOUT_MS = 15000
NEW_SETTLE_MS = 2000

_TOPICS_HEADER = "관련 주제"
_QUERIES_HEADER = "관련 검색어"
_SERIES_LINE = re.compile(r"\d{1,2}월 \d{1,2}일\t(\d+)")
_CHANGE_LINE = re.compile(r"[+-]?[\d,]+%")
_PREV_VALUE = re.compile(r"([+-]?[\d,]+)%\s*$")
_YOY = re.compile(r"([+-]?[\d,]+)%\s*\(전년 동기 대비\)")
_NEW_MARK = "(이전 3개월 대비)"


@dataclass(frozen=True)
class RisingItem:
    """급상승 검색어 · 주제 한 줄.

    Attributes:
        text: 화면에 보이는 이름(공백만 정리).
        change_pct: 변화율(%). 「급등」이면 None.
        breakout: 「급등」 표시면 True.
    """

    text: str
    change_pct: int | None
    breakout: bool


@dataclass(frozen=True)
class TrendsPage:
    """구글 트렌드 한 화면의 자료.

    Attributes:
        layout: 화면 모양. legacy(기존 탐색) 또는 new(새 탐색).
        series: 일별 값, 오래된 것부터. new 는 빈 목록.
        rising_queries: 급상승 연관 검색어.
        rising_topics: 급상승 관련 주제.
        prev_period_pct: new 의 「이전 3개월 대비」 값.
        yoy_pct: new 의 「전년 동기 대비」 값.
        prev_period_breakout: new 의 「이전 3개월 대비」가 「급등」(>5,000% 같은 표시)이면 True.
            이때 prev_period_pct 는 None 이다.
    """

    layout: Literal["legacy", "new"]
    series: list[int]
    rising_queries: list[RisingItem]
    rising_topics: list[RisingItem]
    prev_period_pct: int | None
    yoy_pct: int | None
    prev_period_breakout: bool = False


class TrendsParseError(ValueError):
    """구글 트렌드 화면 글에서 두 모양 중 어느 것도 찾지 못했을 때 발생한다."""


def legacy_url(term: str) -> str:
    """기존 탐색 화면 주소를 만든다.

    Args:
        term: 검색어.

    Returns:
        퍼센트 인코딩한 주소.
    """
    return LEGACY_BASE + quote(term)


def new_url(term: str) -> str:
    """새 탐색 화면 주소를 만든다.

    Args:
        term: 검색어.

    Returns:
        퍼센트 인코딩한 주소.
    """
    return NEW_BASE + quote(term) + NEW_SUFFIX


def _strip_format(text: str) -> str:
    """보이지 않는 방향 문자(Unicode 범주 Cf)를 뺀다."""
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf")


def _clean(text: str) -> str:
    """공백을 한 칸으로 줄인다."""
    return " ".join(text.split())


def _to_int(raw: str) -> int:
    """「+1,150」 · 「-9」 같은 문자열을 정수로 바꾼다."""
    return int(raw.replace(",", ""))


def _parse_series(lines: list[str]) -> list[int]:
    """legacy 의 「날짜 탭 값」 줄을 순서대로 모은다."""
    values: list[int] = []
    for line in lines:
        match = _SERIES_LINE.fullmatch(line)
        if match:
            values.append(int(match.group(1)))
    return values


def _block(lines: list[str], header: str) -> list[str]:
    """머리 줄 다음부터 다음 머리 줄(또는 끝)까지의 줄을 돌려준다."""
    headers = {_TOPICS_HEADER, _QUERIES_HEADER}
    if header not in lines:
        return []
    start = lines.index(header) + 1
    for index in range(start, len(lines)):
        if lines[index] in headers:
            return lines[start:index]
    return lines[start:]


def _parse_rising(lines: list[str]) -> list[RisingItem]:
    """「번호 · 이름 · 변화」 세 줄 묶음을 찾는다."""
    items: list[RisingItem] = []
    index = 0
    while index + 2 < len(lines):
        number, name, change = lines[index], lines[index + 1], lines[index + 2]
        if number.isdigit() and name and (change == "급등" or _CHANGE_LINE.fullmatch(change)):
            if change == "급등":
                items.append(RisingItem(_clean(name), None, True))
            else:
                items.append(RisingItem(_clean(name), _to_int(change.rstrip("%")), False))
            index += 3
        else:
            index += 1
    return items


def _find_pct(pattern: re.Pattern[str], body: str) -> int | None:
    """요약 수치 한 개를 찾는다."""
    match = pattern.search(body)
    return _to_int(match.group(1)) if match else None


def _prev_period(body: str) -> tuple[int | None, bool]:
    """「이전 3개월 대비」 앞 요약 수치를 찾는다.

    「급등」 표시(「급등」 줄 또는 `>5,000%` 같이 `>` 로 시작하는 값)는 숫자가 아니므로
    수치는 None 으로 두고 급등 표시만 True 로 돌려준다.

    Args:
        body: 화면 본문(방향 문자 뺀 글).

    Returns:
        (변화율(%) 또는 None, 급등 여부).
    """
    idx = body.find(_NEW_MARK)
    if idx < 0:
        return None, False
    head = [line.strip() for line in body[:idx].splitlines() if line.strip()]
    if "급등" in head[-3:] or (head and head[-1].startswith(">")):
        return None, True
    match = _PREV_VALUE.search(body[:idx].rstrip())
    return (_to_int(match.group(1)) if match else None), False


def parse_trends_text(text: str) -> TrendsPage:
    """구글 트렌드 화면 글(innerText)을 자료 모양으로 바꾼다(순수 함수).

    Args:
        text: 화면의 본문 글.

    Returns:
        TrendsPage.

    Raises:
        TrendsParseError: 일별 표도 요약 수치도 찾지 못했을 때.
    """
    body = _strip_format(text)
    lines = [line.strip() for line in body.splitlines()]
    series = _parse_series(lines)
    queries = _parse_rising(_block(lines, _QUERIES_HEADER))
    topics = _parse_rising(_block(lines, _TOPICS_HEADER))

    if LEGACY_MARK in body or series:
        return TrendsPage("legacy", series, queries, topics, None, None)

    prev_pct, breakout = _prev_period(body)
    yoy = _find_pct(_YOY, body)
    if prev_pct is None and yoy is None and not breakout and _NEW_MARK not in body:
        raise TrendsParseError("일별 표도 요약 수치도 찾지 못했다")
    return TrendsPage("new", [], queries, topics, prev_pct, yoy, breakout)


_SCRIPT_TEMPLATE = """\
const { writeFile } = await import("node:fs/promises");
const task = await createTaskSpace(__TASK__);
try {
  const page = task.page("p1");
  await page.goto(__LEGACY__);
  await new Promise((r) => setTimeout(r, __LEGACY_WAIT__));
  let info = await page.evaluate(() => ({ url: location.href, text: document.body.innerText }));
  if (!info.text.includes(__LEGACY_MARK__)) {
    await page.goto(__NEW__);
    try {
      await page.waitForFunction(() => document.body.innerText.includes("대비)"), undefined, { timeout: 15000 });
    } catch {
      // 요약이 끝내 안 뜨면 지금 화면 글을 그대로 읽는다
    }
    await new Promise((r) => setTimeout(r, __NEW_SETTLE__));
    info = await page.evaluate(() => ({ url: location.href, text: document.body.innerText }));
  }
  await writeFile(__OUT__, JSON.stringify(info), "utf8");
} finally {
  await task.finish({ keep: [] });
}
"""


def build_script(term: str, out_path: Path) -> str:
    """구글 트렌드 화면을 읽어 out_path 에 쓰는 ego-browser 스크립트를 만든다.

    Args:
        term: 검색어(주소에 퍼센트 인코딩되어 들어간다).
        out_path: 결과 JSON 을 쓸 절대 경로.

    Returns:
        스크립트 본문.
    """
    replacements = {
        "__TASK__": json.dumps(TASK_NAME, ensure_ascii=False),
        "__LEGACY__": json.dumps(legacy_url(term), ensure_ascii=False),
        "__LEGACY_WAIT__": str(LEGACY_WAIT_MS),
        "__LEGACY_MARK__": json.dumps(LEGACY_MARK, ensure_ascii=False),
        "__NEW__": json.dumps(new_url(term), ensure_ascii=False),
        "__NEW_SETTLE__": str(NEW_SETTLE_MS),
        "__OUT__": json.dumps(str(out_path), ensure_ascii=False),
    }
    # 한 번에 바꿔 치환된 값 안의 문자열이 다른 자리표시로 다시 바뀌지 않게 한다.
    return re.sub(r"__[A-Z_]+__", lambda m: replacements[m.group(0)], _SCRIPT_TEMPLATE)


def read_trends(term: str, raw_dir: Path) -> TrendsPage:
    """검색어의 구글 트렌드 화면을 읽어 자료 모양으로 돌려준다.

    Args:
        term: 검색어.
        raw_dir: 원본 결과 JSON 을 둘 폴더(저장소 밖).

    Returns:
        TrendsPage.

    Raises:
        EgoError: ego-browser 실행 실패.
        TrendsParseError: 화면 모양을 알아볼 수 없을 때.
    """
    name = hashlib.sha1(term.encode("utf-8")).hexdigest()[:12]
    out_path = raw_dir / f"{name}.json"
    data = run_ego_script(build_script(term, out_path), out_path)
    text = data.get("text")
    if not isinstance(text, str):
        raise TrendsParseError("결과에 text 필드가 없다")
    return parse_trends_text(text)
