"""YouTubeClient.fetch_channel_by_handle 테스트 (T1-6). 실제 API 는 부르지 않는다 — 가짜 fetch 만 쓴다."""

from __future__ import annotations

import urllib.parse
from typing import Any

from pipeline.api.quota import QuotaBudget
from pipeline.api.youtube import YouTubeClient

FAKE_KEY = "FAKE-KEY-HANDLE-SHOULD-NOT-LEAK"
FAKE_CH = "UC" + "h" * 22


def _client(items: list[dict[str, Any]]) -> tuple[YouTubeClient, QuotaBudget, list[dict[str, list[str]]]]:
    seen: list[dict[str, list[str]]] = []

    def fetch(url: str) -> dict[str, Any]:
        parsed = urllib.parse.urlparse(url)
        seen.append(urllib.parse.parse_qs(parsed.query))
        return {"items": items}

    budget = QuotaBudget()
    return YouTubeClient(FAKE_KEY, budget, fetch=fetch), budget, seen


def _item() -> dict[str, Any]:
    return {
        "id": FAKE_CH,
        "snippet": {"title": "가짜 채널", "description": "", "publishedAt": "2020-01-01T00:00:00Z",
                    "country": "KR"},
        "statistics": {"subscriberCount": "1200", "viewCount": "5", "videoCount": "2"},
    }


def test_handle_accepts_plain_slash_and_encoded_forms() -> None:
    """@핸들, /@핸들, URL 인코딩된 /@%… 모두 forHandle 의 '@…' 형태로 보낸다."""
    client, _, seen = _client([_item()])
    for raw in ("@abc", "/@abc", "/@%EC%B4%88"):
        client.fetch_channel_by_handle(raw)
    assert [p["forHandle"] for p in seen] == [["@abc"], ["@abc"], ["@초"]]
    assert seen[0]["part"] == ["snippet,statistics"]


def test_handle_returns_stats_and_spends_one_unit() -> None:
    """찾으면 채널 통계를 돌려주고 1유닛을 쓴다."""
    client, budget, _ = _client([_item()])
    stats = client.fetch_channel_by_handle("@abc")
    assert stats is not None
    assert stats.channel_id == FAKE_CH
    assert stats.subscribers == 1200
    assert budget.used == 1


def test_handle_returns_none_when_not_found() -> None:
    """없으면 None."""
    client, _, _ = _client([])
    assert client.fetch_channel_by_handle("@nobody") is None
