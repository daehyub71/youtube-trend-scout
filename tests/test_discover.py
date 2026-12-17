"""발굴 단계 테스트 (T1-6 · T1-7). 실제 브라우저 · 실제 API 는 부르지 않는다 — 가짜 검색 · 가짜 fetch 만 쓴다."""

from __future__ import annotations

import json
import pathlib
import urllib.parse
from collections.abc import Callable
from typing import Any

import pytest

from pipeline.api.quota import QuotaBudget
from pipeline.api.youtube import YouTubeClient
from pipeline.discover import Candidate, admit, collect, resolve, shortlist
from pipeline.ego.search import EgoError
from pipeline.models import ChannelCard, ChannelStats, VideoHit
from pipeline.store import Store

FAKE_KEY = "FAKE-KEY-DISCOVER-SHOULD-NOT-LEAK"
CH_A = "UC" + "a" * 22
CH_B = "UC" + "b" * 22
NOW = "2026-12-15T00:00:00Z"
UNSAFE = ["도박", "카지노"]


def hit(href: str, views: int | None, query: str = "q1", name: str = "가짜 채널") -> VideoHit:
    """가짜 영상 칸 한 건."""
    return VideoHit(
        video_id="vid" + str(views),
        title="가짜 영상",
        channel_name=name,
        channel_href=href,
        views=views,
        age_text="1일 전",
        query=query,
        filter_name="none",
    )


def card(href: str, subs: int | None, query: str = "q1", name: str = "가짜 채널") -> ChannelCard:
    """가짜 채널 칸 한 건."""
    return ChannelCard(channel_href=href, name=name, subscribers=subs, query=query)


def make_search(
    table: dict[str, tuple[list[VideoHit], list[ChannelCard]]],
    fail: set[str] | None = None,
) -> Callable[[str, str, pathlib.Path], tuple[list[VideoHit], list[ChannelCard]]]:
    """(검색어, 필터) → 결과 표를 돌려주는 가짜 검색. fail 에 든 검색어는 EgoError."""

    def fake(query: str, filter_name: str, out: pathlib.Path) -> tuple[list[VideoHit], list[ChannelCard]]:
        if fail and query in fail:
            raise EgoError("가짜 실패")
        return table.get(query, ([], []))

    return fake


def no_pause() -> None:
    """테스트용 빈 쉼."""


def test_discover_collect_groups_same_channel_across_queries(tmp_path: pathlib.Path) -> None:
    """두 검색어에서 같은 채널이 나오면 한 후보로 묶고 최고 조회수 · 구독자 · 출현 수를 센다."""
    table = {
        "q1": ([hit("/@fakeA", 5000)], [card("/@fakeA", 12000)]),
        "q2": ([hit("/@fakeA", 3000, query="q2")], []),
    }
    cands = collect(["q1", "q2"], ["none"], make_search(table), tmp_path, no_pause)
    assert len(cands) == 1
    c = cands[0]
    assert c.channel_href == "/@fakeA"
    assert c.best_views == 5000
    assert c.subscribers == 12000
    assert c.hits == 2
    assert c.queries == ("q1", "q2")


def test_discover_collect_merges_percent_encoded_href(tmp_path: pathlib.Path) -> None:
    """URL 인코딩된 href 와 원문 href 는 같은 채널로 합친다."""
    encoded = urllib.parse.quote("/@가짜")
    table = {"q1": ([hit(encoded, 100)], [card("/@가짜", None)])}
    cands = collect(["q1"], ["none"], make_search(table), tmp_path, no_pause)
    assert [c.channel_href for c in cands] == ["/@가짜"]
    # 같은 검색 쪽수 안의 영상 칸 · 채널 칸은 출현 한 번으로 센다
    assert cands[0].hits == 1


def test_discover_collect_skips_failed_search_and_keeps_others(tmp_path: pathlib.Path) -> None:
    """한 검색이 EgoError 로 실패해도 나머지 결과로 계속한다."""
    table = {"ok": ([hit("/@fakeA", 9000)], [])}
    cands = collect(["bad", "ok"], ["none"], make_search(table, fail={"bad"}), tmp_path, no_pause)
    assert [c.channel_href for c in cands] == ["/@fakeA"]


def test_discover_collect_raises_when_every_search_fails(tmp_path: pathlib.Path) -> None:
    """전부 실패하면 EgoError 를 낸다."""
    with pytest.raises(EgoError):
        collect(["a", "b"], ["none"], make_search({}, fail={"a", "b"}), tmp_path, no_pause)


def test_discover_collect_pauses_between_calls_and_names_raw_files(tmp_path: pathlib.Path) -> None:
    """호출 사이에만 쉬고, 원본 파일 이름은 검색어 번호와 필터 이름으로 정한다."""
    seen: list[str] = []
    pauses: list[int] = []

    def fake(query: str, filter_name: str, out: pathlib.Path) -> tuple[list[VideoHit], list[ChannelCard]]:
        seen.append(out.name)
        return [], []

    collect(["a", "b"], ["none", "week"], fake, tmp_path, lambda: pauses.append(1))
    assert seen == ["00_none.json", "00_week.json", "01_none.json", "01_week.json"]
    assert len(pauses) == 3


def test_discover_shortlist_threshold_uses_subscribers_when_known() -> None:
    """구독자를 알면 구독자 문턱, 모르면 최고 조회수 문턱으로 거른다."""
    cands = [
        Candidate("/@small", "작은", 9999, 500, 1, ("q",)),
        Candidate("/@mid", "중간", 0, 1000, 1, ("q",)),
        Candidate("/@unknown_ok", "모름 통과", 3000, None, 1, ("q",)),
        Candidate("/@unknown_no", "모름 탈락", 2999, None, 1, ("q",)),
    ]
    picked = {c.channel_href for c in shortlist(cands)}
    assert picked == {"/@mid", "/@unknown_ok"}


def test_discover_shortlist_sorts_by_hits_then_views_then_href() -> None:
    """정렬은 출현 수 → 최고 조회수 → href 순이다(여러 검색 쪽에 나온 채널이 앞선다)."""
    cands = [
        Candidate("/@b", "b", 5000, 2000, 1, ("q",)),
        Candidate("/@a", "a", 5000, 2000, 3, ("q",)),
        Candidate("/@c", "c", 5000, 2000, 3, ("q",)),
        Candidate("/@top", "t", 9000, 2000, 1, ("q",)),
        Candidate("/@hot", "h", 4000, 2000, 4, ("q",)),
    ]
    assert [c.channel_href for c in shortlist(cands)] == ["/@hot", "/@a", "/@c", "/@top", "/@b"]


def test_discover_shortlist_default_limit_is_100() -> None:
    """기본 limit 은 100이다."""
    cands = [Candidate(f"/@n{i}", "n", 10000 - i, 2000, 1, ("q",)) for i in range(150)]
    assert len(shortlist(cands)) == 100


def test_discover_shortlist_applies_limit() -> None:
    """limit 개만 돌려준다."""
    cands = [Candidate(f"/@n{i}", "n", 10000 - i, 2000, 1, ("q",)) for i in range(5)]
    assert len(shortlist(cands, limit=2)) == 2


def _resolve_client(handler: Callable[[str, dict[str, list[str]]], dict[str, Any]]) -> tuple[YouTubeClient, list[str]]:
    """가짜 fetch 로 만든 YouTubeClient 와 호출 URL 기록."""
    urls: list[str] = []

    def fetch(url: str) -> dict[str, Any]:
        urls.append(url)
        parsed = urllib.parse.urlparse(url)
        endpoint = parsed.path.rsplit("/", 1)[-1]
        return handler(endpoint, urllib.parse.parse_qs(parsed.query))

    return YouTubeClient(FAKE_KEY, QuotaBudget(), fetch=fetch), urls


def _channel_item(cid: str, title: str = "가짜 채널") -> dict[str, Any]:
    return {
        "id": cid,
        "snippet": {"title": title, "description": "", "publishedAt": "2020-01-01T00:00:00Z"},
        "statistics": {"subscriberCount": "5000", "viewCount": "1", "videoCount": "1"},
    }


def test_discover_resolve_handle_and_channel_paths() -> None:
    """/@핸들 은 forHandle 로, /channel/UC 는 id 로 찾는다. 찾지 못하면 건너뛴다."""

    def handler(endpoint: str, params: dict[str, list[str]]) -> dict[str, Any]:
        if "forHandle" in params:
            if params["forHandle"] == ["@fakeA"]:
                return {"items": [_channel_item(CH_A, "핸들 채널")]}
            return {"items": []}
        return {"items": [_channel_item(params["id"][0])]}

    client, urls = _resolve_client(handler)
    cands = [
        Candidate("/@fakeA", "a", 1, None, 1, ("q",)),
        Candidate("/@missing", "m", 1, None, 1, ("q",)),
        Candidate(f"/channel/{CH_B}", "b", 1, None, 1, ("q",)),
        Candidate("/c/other", "x", 1, None, 1, ("q",)),
    ]
    pairs = resolve(cands, client)
    assert [(c.channel_href, s.channel_id) for c, s in pairs] == [
        ("/@fakeA", CH_A),
        (f"/channel/{CH_B}", CH_B),
    ]
    # 핸들 2번 + 채널 1번, 알 수 없는 형식은 호출 없음
    assert len(urls) == 3


def test_discover_admit_counts_reasons_and_stores_clean_channel(tmp_path: pathlib.Path) -> None:
    """admit 은 사유별로 세고, 통과한 채널만 저장하며 소개의 연락처는 지운다."""
    with Store(tmp_path / "t.sqlite") as store:
        good = ChannelStats(CH_A, "가짜 등산 채널", "문의 fake@example.com 010-1234-5678", 5000, 1, 1, "2020-01-01T00:00:00Z", "KR")
        foreign = ChannelStats(CH_B, "Fake Hiking", "english only", 5000, 1, 1, "2020-01-01T00:00:00Z", "US")
        unsafe = ChannelStats("UC" + "c" * 22, "가짜 카지노 채널", "", 5000, 1, 1, "2020-01-01T00:00:00Z", "KR")
        blocked = ChannelStats("UC" + "d" * 22, "가짜 등산 차단", "", 5000, 1, 1, "2020-01-01T00:00:00Z", "KR")
        store.block(blocked.channel_id, "테스트", NOW)
        pairs = [
            (Candidate("/@good", "g", 1, 5000, 1, ("q1",)), good),
            (Candidate("/@foreign", "f", 1, 5000, 1, ("q1",)), foreign),
            (Candidate("/@unsafe", "u", 1, 5000, 1, ("q1",)), unsafe),
            (Candidate("/@blocked", "b", 1, 5000, 1, ("q1",)), blocked),
        ]
        first = admit(pairs, store, "hiking", NOW, UNSAFE)
        assert first == {"new": 1, "known": 0, "not_korean": 1, "unsafe": 1, "blocked": 1}
        assert store.channels_for_topic("hiking") == [CH_A]
        info = store.channel_info(CH_A)
        assert info is not None
        assert "@" not in info["description"]
        assert "010-1234" not in info["description"]
        assert "[연락처 삭제]" in info["description"]

        second = admit(pairs[:1], store, "hiking", NOW, UNSAFE)
        assert second == {"new": 0, "known": 1, "not_korean": 0, "unsafe": 0, "blocked": 0}


def test_discover_admit_uses_empty_handle_for_channel_href(tmp_path: pathlib.Path) -> None:
    """핸들 href 가 아니면 저장 시 핸들은 빈 값이다(에러 없이 통과)."""
    with Store(tmp_path / "t.sqlite") as store:
        stats = ChannelStats(CH_A, "가짜 등산 채널", "", 5000, 1, 1, "2020-01-01T00:00:00Z", "KR")
        counts = admit([(Candidate(f"/channel/{CH_A}", "g", 1, 5000, 1, ("q1",)), stats)], store, "hiking", NOW, UNSAFE)
        assert counts["new"] == 1


def test_discover_cached_search_reuses_same_day_pages(tmp_path: pathlib.Path) -> None:
    """같은 검색어 · 필터의 원문이 있으면 브라우저를 부르지 않고 다시 쓴다(D52)."""
    from pipeline.discover import CachedSearch

    calls: list[tuple[str, str]] = []
    pauses: list[int] = []

    def fake_search(query: str, filter_name: str, out_path: pathlib.Path) -> tuple[list[Any], list[Any]]:
        calls.append((query, filter_name))
        out_path.write_text(json.dumps({"q": query, "fn": filter_name, "vids": [], "chans": []}), "utf-8")
        return [], []

    cached = CachedSearch(fake_search, lambda: pauses.append(1))
    first = tmp_path / "00_none.json"
    cached("가짜 검색어", "none", first)
    cached("가짜 검색어", "none", first)  # 원문 다시 씀
    cached("다른 검색어", "none", first)  # 검색어가 달라 새로 읽음
    assert calls == [("가짜 검색어", "none"), ("다른 검색어", "none")]
    assert cached.reused == 1 and cached.real_calls == 2
    assert pauses == [1]  # 실제로 읽을 때만, 첫 쪽 앞에서는 쉬지 않는다
