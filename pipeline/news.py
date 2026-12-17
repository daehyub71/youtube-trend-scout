"""언론사 RSS 뉴스 모으기 (T7-7, F13) — 표준 라이브러리, 네트워크는 주입 가능.

피드 목록은 config/news_feeds.json({"source", "url"} 목록, ai-glasses-portal 의 언론사 RSS 와
같은 피드). 제목만 본다: 주제 낱말이 제목에 있는 기사만 싣고, 기사 본문 · 설명은 저장하지 않는다.
최근 7일(기준일 포함), 주소 중복 제거, 최대 6건, 최신순.
결과는 CACHE/news/<주제>-<주>.json 에 쓴다.
"""

from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import json
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Final
from urllib.parse import urlparse

from pipeline.paths import cache_dir

ROOT: Final[Path] = Path(__file__).resolve().parents[1]
FEEDS_PATH: Final[Path] = ROOT / "config" / "news_feeds.json"
TOPICS_PATH: Final[Path] = ROOT / "config" / "topics.json"
USER_AGENT: Final[str] = "channel-radar/0.1"
TIMEOUT_S: Final[float] = 15.0
MAX_BYTES: Final[int] = 1024 * 1024
WINDOW_DAYS: Final[int] = 7
MAX_ITEMS: Final[int] = 6
SCHEMA: Final[str] = "news/1"
KST: Final[dt.timezone] = dt.timezone(dt.timedelta(hours=9))
UNSAFE_MARKERS: Final[tuple[bytes, ...]] = (b"<!doctype", b"<!entity")
ITEM_TAGS: Final[frozenset[str]] = frozenset({"item", "entry"})

Fetch = Callable[[str], bytes]


class FeedError(Exception):
    """피드를 받거나 읽지 못했다. 사유 문구만 가진다(주소는 넣지 않는다)."""


def _local(tag: object) -> str:
    """네임스페이스를 뗀 태그 이름."""
    return str(tag).rsplit("}", 1)[-1]


def _text(elem: ET.Element, names: tuple[str, ...]) -> str:
    """자식 가운데 첫 번째로 값이 있는 것의 글자."""
    for name in names:
        for child in elem:
            if _local(child.tag) == name:
                value = "".join(child.itertext()).strip()
                if value:
                    return value
    return ""


def _link(elem: ET.Element) -> str:
    """RSS 의 `<link>` 글자 또는 Atom 의 대체(alternate) `href`."""
    for child in elem:
        if _local(child.tag) != "link":
            continue
        href = (child.get("href") or "").strip()
        if href and child.get("rel", "alternate") == "alternate":
            return href
        if (child.text or "").strip():
            return (child.text or "").strip()
    return ""


def parse_feed(xml_bytes: bytes) -> list[dict[str, str]]:
    """RSS 2.0 또는 Atom 피드의 항목 목록(title · link · pub_date)을 돌려준다.

    DOCTYPE · ENTITY 선언이 있는 피드는 외부 엔티티 · 폭탄 공격을 피하려고 읽지 않는다(빈 목록).

    Args:
        xml_bytes: 피드 원본 바이트.

    Returns:
        항목 사전 목록.

    Raises:
        FeedError: XML 이 깨져 읽을 수 없을 때.
    """
    if any(marker in xml_bytes.lower() for marker in UNSAFE_MARKERS):
        return []
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        raise FeedError("XML 을 읽을 수 없다") from None
    items: list[dict[str, str]] = []
    for elem in root.iter():
        if _local(elem.tag) not in ITEM_TAGS:
            continue
        items.append(
            {
                "title": _text(elem, ("title",)),
                "link": _link(elem),
                "pub_date": _text(elem, ("pubDate", "published", "updated")),
            }
        )
    return items


def fetch_feed(url: str) -> bytes:
    """피드 주소를 받아 본문 바이트를 돌려준다(시간 제한 15초, 최대 1MB).

    Args:
        url: 피드 주소.

    Returns:
        응답 본문.

    Raises:
        FeedError: 연결 · HTTP 오류 · 시간 초과.
    """
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as resp:
            body: bytes = resp.read(MAX_BYTES)
    except urllib.error.HTTPError as exc:
        raise FeedError(f"HTTP {exc.code}") from None
    except (urllib.error.URLError, OSError, ValueError):
        raise FeedError("연결 실패") from None
    return body


def kst_date(pub_date: str) -> dt.date | None:
    """RFC 822(RSS pubDate) 또는 ISO 8601(Atom) 게시 시각을 KST 날짜로 바꾼다. 읽을 수 없으면 None."""
    text = pub_date.strip()
    try:
        moment = email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError):
        try:
            moment = dt.datetime.fromisoformat(text)
        except ValueError:
            return None
    if moment.tzinfo is None:
        return None
    return moment.astimezone(KST).date()


def topic_keywords(topic: str, topics: dict[str, Any]) -> list[str]:
    """뉴스용 주제 낱말. config/topics.json 의 news_keywords 가 있으면 그것, 없으면 keywords.

    영상 제목용 낱말(예: 「정상」 「독서」)은 기사 제목에서 「정상회담」 「구독서비스」에 걸려
    뉴스에는 따로 좁힌 목록을 쓴다. 「-」로 시작하는 낱말은 지울 말이다(is_on_topic 참고).
    """
    entry = topics.get(topic, {})
    news = [str(word) for word in entry.get("news_keywords") or []]
    keywords = [str(word) for word in entry.get("keywords", [])]
    if not any(word.strip() and not word.startswith("-") for word in news):
        # 지울 말만 있으면 찾을 말은 영상 제목용 낱말을 쓴다.
        return keywords + news
    return news


def is_on_topic(title: str, keywords: Sequence[str]) -> bool:
    """제목(공백 뺀 소문자)에 주제 낱말이 하나라도 있는지.

    「-구독서」처럼 「-」로 시작하는 낱말은 비교 전에 제목에서 지운다(「구독서비스」가 「독서」로 걸리지 않게).
    """
    squashed = "".join(title.split()).lower()
    for word in keywords:
        if word.startswith("-") and len(word) > 1:
            squashed = squashed.replace(word[1:].replace(" ", "").lower(), " ")
    return any(
        word.replace(" ", "").lower() in squashed
        for word in keywords
        if word.strip() and not word.startswith("-")
    )


def collect_news(
    feeds: Sequence[dict[str, str]],
    keywords: Sequence[str],
    today: dt.date,
    fetch: Fetch = fetch_feed,
) -> tuple[list[dict[str, str]], list[str]]:
    """피드 여러 개를 받아 주제 기사 목록을 만든다(최근 7일, 주소 중복 제거, 최대 6건, 최신순).

    Args:
        feeds: {"source", "url"} 목록.
        keywords: 주제 낱말.
        today: 기준일(이보다 뒤 기사 · 7일 넘은 기사는 버린다).
        fetch: 주소 → 바이트 함수(테스트에서는 가짜).

    Returns:
        (기사 목록 — title · url · source · published, 실패한 피드 이름 목록).
    """
    earliest = today - dt.timedelta(days=WINDOW_DAYS - 1)
    rows: dict[str, dict[str, str]] = {}
    failed: list[str] = []
    for feed in feeds:
        source = str(feed["source"])
        try:
            items = parse_feed(fetch(str(feed["url"])))
        except FeedError:
            failed.append(source)
            continue
        for item in items:
            url = item["link"].strip()
            parsed = urlparse(url)
            if parsed.scheme not in ("http", "https") or not parsed.hostname:
                continue
            title = " ".join(item["title"].split())
            published = kst_date(item["pub_date"])
            if not title or published is None or not (earliest <= published <= today):
                continue
            if not is_on_topic(title, keywords) or url in rows:
                continue
            rows[url] = {
                "title": title,
                "url": url,
                "source": source,
                "published": published.isoformat(),
            }
    ordered = sorted(rows.values(), key=lambda row: (row["published"], row["title"]), reverse=True)
    return ordered[:MAX_ITEMS], failed


def run_news(
    topic: str,
    week: str,
    feeds: Sequence[dict[str, str]],
    today: dt.date,
    cache: Path,
    fetch: Fetch = fetch_feed,
) -> dict[str, Any]:
    """주제 한 개의 뉴스를 모아 CACHE/news/<주제>-<주>.json 에 쓴다.

    Args:
        topic: 주제 키.
        week: ISO 주 문자열.
        feeds: 피드 목록(config/news_feeds.json).
        today: 기준일.
        cache: 자료 폴더(CACHE).
        fetch: 주소 → 바이트 함수.

    Returns:
        저장한 자료 사전.
    """
    topics = json.loads(TOPICS_PATH.read_text(encoding="utf-8"))
    items, failed = collect_news(feeds, topic_keywords(topic, topics), today, fetch)
    data: dict[str, Any] = {
        "schema": SCHEMA,
        "topic": topic,
        "week": week,
        "asof": today.isoformat(),
        "items": items,
        "failed_feeds": failed,
    }
    out_dir = cache / "news"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{topic}-{week}.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return data


def main(argv: Sequence[str] | None = None) -> int:
    """CLI: python -m pipeline.news --topic hiking --week 2026-W51 (네트워크로 피드를 받는다)."""
    parser = argparse.ArgumentParser(description="언론사 RSS 뉴스 모으기")
    parser.add_argument("--topic", required=True)
    parser.add_argument("--week", required=True)
    args = parser.parse_args(argv)
    feeds = json.loads(FEEDS_PATH.read_text(encoding="utf-8"))
    data = run_news(args.topic, args.week, feeds, dt.datetime.now(KST).date(), cache_dir())
    print(f"뉴스 {len(data['items'])}건 · 실패한 피드 {len(data['failed_feeds'])}개")
    return 0


if __name__ == "__main__":
    sys.exit(main())
