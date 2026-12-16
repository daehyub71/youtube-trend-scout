"""시드 채널 · resolve 건너뛰기 테스트 (T1-6 보조). 실제 API 는 부르지 않는다 — 가짜 fetch 만 쓴다."""

from __future__ import annotations

import pathlib
import urllib.parse
from typing import Any

import pytest

from pipeline.api.quota import QuotaBudget, QuotaExceeded
from pipeline.api.youtube import YouTubeApiError, YouTubeClient
from pipeline.discover import Candidate, admit_seeds, resolve
from pipeline.store import Store

FAKE_KEY = "FAKE-KEY-SEEDS-SHOULD-NOT-LEAK"
SEED_A = "UC" + "s" * 22
SEED_B = "UC" + "t" * 22
NOW = "2026-12-15T00:00:00Z"


def _client(handler: Any) -> YouTubeClient:
    def fetch(url: str) -> dict[str, Any]:
        parsed = urllib.parse.urlparse(url)
        endpoint = parsed.path.rsplit("/", 1)[-1]
        return handler(endpoint, urllib.parse.parse_qs(parsed.query))

    return YouTubeClient(FAKE_KEY, QuotaBudget(), fetch=fetch)


def _item(cid: str, title: str = "가짜 시드") -> dict[str, Any]:
    return {
        "id": cid,
        "snippet": {"title": title, "description": "문의 seed@example.com", "publishedAt": "2020-01-01T00:00:00Z"},
        "statistics": {"subscriberCount": "3000", "viewCount": "1", "videoCount": "1"},
    }


def test_seeds_admitted_without_language_or_word_check(tmp_path: pathlib.Path) -> None:
    """시드는 한국어 · 낱말 검사 없이 들어가고, 차단된 시드만 뺀다. 소개 연락처는 지운다."""

    def handler(endpoint: str, params: dict[str, list[str]]) -> dict[str, Any]:
        return {"items": [_item(c) for c in params["id"][0].split(",")]}

    with Store(tmp_path / "seed.sqlite") as store:
        store.block(SEED_B, "테스트 차단", NOW)
        count = admit_seeds([SEED_A, SEED_B], _client(handler), store, "hiking", NOW)
        assert count == 1
        assert store.channels_for_topic("hiking") == [SEED_A]
        info = store.channel_info(SEED_A)
        assert info is not None
        assert "@" not in info["description"]


def test_seeds_empty_list_makes_no_calls(tmp_path: pathlib.Path) -> None:
    """시드가 없으면 API 를 부르지 않는다."""
    calls: list[str] = []

    def handler(endpoint: str, params: dict[str, list[str]]) -> dict[str, Any]:
        calls.append(endpoint)
        return {"items": []}

    with Store(tmp_path / "seed.sqlite") as store:
        assert admit_seeds([], _client(handler), store, "hiking", NOW) == 0
    assert calls == []


def test_resolve_skips_channel_on_api_error_and_keeps_going() -> None:
    """한 채널 조회가 YouTubeApiError 면 건너뛰고 나머지를 계속 찾는다."""

    def handler(endpoint: str, params: dict[str, list[str]]) -> dict[str, Any]:
        if params.get("forHandle") == ["@bad"]:
            raise YouTubeApiError("서버 오류", status=500)
        if params.get("forHandle") == ["@good"]:
            return {"items": [_item(SEED_A, "좋은 채널")]}
        return {"items": []}

    cands = [Candidate("/@bad", "b", 1, None, 1, ("q",)), Candidate("/@good", "g", 1, None, 1, ("q",))]
    pairs = resolve(cands, _client(handler))
    assert [c.channel_href for c, _ in pairs] == ["/@good"]


def test_resolve_lets_quota_exceeded_propagate() -> None:
    """쿼터 초과는 건너뛰지 않고 전파한다."""

    def handler(endpoint: str, params: dict[str, list[str]]) -> dict[str, Any]:
        return {"items": []}

    client = _client(handler)
    client.budget.daily_limit = 0
    with pytest.raises(QuotaExceeded):
        resolve([Candidate("/@x", "x", 1, None, 1, ("q",))], client)
