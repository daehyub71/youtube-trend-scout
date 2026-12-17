"""pipeline.news 테스트 — RSS 읽기 · 주제 거르기 · 기간 · 중복 · 최대 개수 · 실패 피드.

가짜 피드(tests/fixtures/rss_*.xml)와 가짜 받기 함수만 쓴다. 네트워크는 호출하지 않는다.
"""

from __future__ import annotations

import datetime as dt
import json
import pathlib
from typing import Any

import pytest

from pipeline import news
from pipeline.news import FeedError, collect_news, kst_date, parse_feed

FIXTURES = pathlib.Path(__file__).parent / "fixtures"
KEYWORDS = ["등산", "하이킹", "AI 활용"]
TODAY = dt.date(2026, 12, 16)


def _fixture(name: str) -> bytes:
    """tests/fixtures 파일 바이트."""
    return (FIXTURES / name).read_bytes()


def test_news_parse_feed_rss_items() -> None:
    """RSS 2.0 항목의 제목 · 링크 · 날짜를 읽는다."""
    items = parse_feed(_fixture("rss_sample.xml"))
    assert len(items) == 5
    assert items[0]["title"] == "겨울 등산 장비 고르는 법"
    assert items[0]["link"] == "https://news.example.test/a/1"


def test_news_parse_feed_atom_href_link() -> None:
    """Atom 항목은 alternate href 를 링크로 쓴다."""
    items = parse_feed(_fixture("rss_atom.xml"))
    assert items[0]["link"] == "https://news.example.test/b/1"
    assert items[0]["pub_date"] == "2026-12-16T10:00:00+09:00"


def test_news_parse_feed_doctype_is_skipped() -> None:
    """DOCTYPE 선언이 있는 피드는 읽지 않는다(빈 목록)."""
    assert parse_feed(_fixture("rss_doctype.xml")) == []


def test_news_parse_feed_broken_xml_raises() -> None:
    """깨진 XML 은 FeedError."""
    with pytest.raises(FeedError):
        parse_feed(b"<rss><channel>")


def test_news_kst_date_converts_timezone() -> None:
    """UTC 시각도 KST 날짜로 바꾼다. 시간대가 없으면 None."""
    assert kst_date("Tue, 15 Dec 2026 23:30:00 +0000") == dt.date(2026, 12, 16)
    assert kst_date("2026-12-16T10:00:00+09:00") == dt.date(2026, 12, 16)
    assert kst_date("2026-12-16T10:00:00") is None
    assert kst_date("어제") is None


def test_news_collect_filters_topic_window_and_dedupes() -> None:
    """주제 낱말이 제목에 있고 7일 안인 기사만, 주소 중복은 한 번만 싣는다."""
    feeds = [{"source": "가짜 신문", "url": "https://feed.example.test/rss"}]
    rss = _fixture("rss_sample.xml")
    rows, failed = collect_news(feeds, KEYWORDS, TODAY, fetch=lambda _url: rss)
    titles = [row["title"] for row in rows]
    assert titles == ["겨울 등산 장비 고르는 법", "AI 활용 강의 후기"]
    assert failed == []
    assert rows[0]["source"] == "가짜 신문"
    assert rows[0]["published"] == "2026-12-16"


def test_news_collect_matches_title_only_and_limits_count() -> None:
    """본문 · 설명 없이 제목만 본다. 최대 6건, 최신순."""
    many = "".join(
        f'<item><title>등산 기사 {i}</title><link>https://n.example.test/{i}</link>'
        f"<pubDate>Wed, 16 Dec 2026 0{i % 9}:00:00 +0900</pubDate></item>"
        for i in range(9)
    )
    xml = f'<rss version="2.0"><channel>{many}</channel></rss>'.encode()
    rows, _ = collect_news(
        [{"source": "가짜", "url": "https://f.test"}], KEYWORDS, TODAY, fetch=lambda _u: xml
    )
    assert len(rows) == 6
    assert rows[0]["published"] == "2026-12-16"


def test_news_collect_skips_failed_feed() -> None:
    """받기에 실패한 피드는 failed 에 이름만 남기고 다음 피드를 계속 읽는다."""
    feeds = [
        {"source": "깨진", "url": "https://bad.test"},
        {"source": "가짜", "url": "https://ok.test"},
    ]

    def fetch(url: str) -> bytes:
        if "bad" in url:
            raise FeedError("연결 실패")
        return _fixture("rss_sample.xml")

    rows, failed = collect_news(feeds, KEYWORDS, TODAY, fetch=fetch)
    assert failed == ["깨진"]
    assert len(rows) == 2


def test_news_run_writes_cache_file(tmp_path: pathlib.Path) -> None:
    """run_news 는 CACHE/news/<주제>-<주>.json 에 쓴다(가짜 받기)."""
    rss = _fixture("rss_sample.xml")
    feeds = [{"source": "가짜 신문", "url": "https://feed.example.test/rss"}]
    # 주제 낱말은 config/topics.json 에서 읽으므로 hiking 의 「등산」 「하이킹」 등이 쓰인다
    data: dict[str, Any] = news.run_news(
        "hiking", "2026-W51", feeds, TODAY, tmp_path, fetch=lambda _u: rss
    )
    saved = json.loads((tmp_path / "news" / "hiking-2026-W51.json").read_text(encoding="utf-8"))
    assert saved == data
    assert saved["schema"] == "news/1"
    assert any(item["title"] == "겨울 등산 장비 고르는 법" for item in saved["items"])


def test_news_feeds_config_has_fifteen_sources() -> None:
    """설정 파일: 출처와 주소만 있는 피드 15개(IT 언론사 10 + 일반 · 문화 5 — 등산 · 책 기사용)."""
    feeds = json.loads((news.FEEDS_PATH).read_text(encoding="utf-8"))
    assert len(feeds) == 15
    assert len({f["url"] for f in feeds}) == 15
    assert all(set(f) == {"source", "url"} for f in feeds)
    assert all(str(f["url"]).startswith("http") for f in feeds)


def test_news_exclusion_words_and_news_keywords() -> None:
    """「-」 낱말은 제목에서 지운 뒤 비교하고, news_keywords 가 있으면 keywords 대신 쓴다."""
    from pipeline.news import is_on_topic, topic_keywords

    words = ["독서", "-구독서"]
    assert not is_on_topic("가짜회사, 구독서비스 출시", words)
    assert is_on_topic("가짜 도서관 독서 모임 열려", words)
    topics = {"t": {"keywords": ["정상"], "news_keywords": ["등산객", "-정상회담"]}}
    assert topic_keywords("t", topics) == ["등산객", "-정상회담"]
    assert topic_keywords("u", {"u": {"keywords": ["정상"]}}) == ["정상"]


def test_news_only_exclusion_words_fall_back_to_keywords() -> None:
    """news_keywords 에 지울 말만 있으면 찾을 말은 keywords 를 쓴다."""
    topics = {"t": {"keywords": ["등산"], "news_keywords": ["-등반영"]}}
    words = news.topic_keywords("t", topics)
    assert news.is_on_topic("겨울 등산 안전 수칙", words)
    assert not news.is_on_topic("등반영 소식", words)
