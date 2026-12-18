"""발굴 단계 테스트 (T1-6 · T1-7 · D67). 실제 API 는 부르지 않는다 — 가짜 fetch 만 쓴다."""

from __future__ import annotations

import pathlib
import urllib.parse
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest

from pipeline.api.quota import QuotaBudget
from pipeline.api.youtube import YouTubeClient
from pipeline.discover import (
    DiscoverError,
    admit,
    api_search_fn,
    apply_subscriber_floor,
    collect,
    discover_topic,
    resolve,
    run_auto,
    shortlist,
    stale_topics,
)
from pipeline.models import ChannelStats
from pipeline.store import Store

FAKE_KEY = "FAKE-KEY-DISCOVER-SHOULD-NOT-LEAK"
CH_A = "UC" + "a" * 22
CH_B = "UC" + "b" * 22
NOW = "2026-12-15T00:00:00Z"
NOW_DT = datetime(2026, 12, 18, 6, 30, tzinfo=UTC)
UNSAFE = ["도박", "카지노"]


def _recording_client(
    search_items: list[dict[str, Any]] | None = None,
) -> tuple[YouTubeClient, list[dict[str, list[str]]]]:
    """search.list 호출 파라미터를 기록하고, channels 는 가짜 통계를 돌려주는 클라이언트."""
    calls: list[dict[str, list[str]]] = []

    def fetch(url: str) -> dict[str, Any]:
        parsed = urllib.parse.urlparse(url)
        params = urllib.parse.parse_qs(parsed.query)
        endpoint = parsed.path.rsplit("/", 1)[-1]
        if endpoint == "search":
            calls.append(params)
            return {"items": list(search_items or [])}
        ids = params.get("id", [""])[0].split(",")
        return {"items": [_channel_item(cid, "가짜 등산 채널") for cid in ids if cid]}

    return YouTubeClient(FAKE_KEY, QuotaBudget(), fetch=fetch), calls


def _search_item(cid: str, title: str = "가짜 채널") -> dict[str, Any]:
    return {"id": {"videoId": "v" + cid[2:10]}, "snippet": {"channelId": cid, "channelTitle": title}}


def _channel_item(cid: str, title: str = "가짜 채널") -> dict[str, Any]:
    return {
        "id": cid,
        "snippet": {"title": title, "description": "", "publishedAt": "2020-01-01T00:00:00Z"},
        "statistics": {"subscriberCount": "5000", "viewCount": "1", "videoCount": "1"},
    }


def _fake_search(
    table: dict[str, list[str]], spend: QuotaBudget | None = None
) -> tuple[Callable[[str, str], list[tuple[str, str]]], list[tuple[str, str]]]:
    """(검색어, 필터) → 채널 id 목록을 돌려주는 가짜 검색. 호출 기록과 (선택) 쿼터 지출을 남긴다."""
    seen: list[tuple[str, str]] = []

    def fake(query: str, filter_name: str) -> list[tuple[str, str]]:
        seen.append((query, filter_name))
        if spend is not None:
            spend.spend(100)
        return [(cid, "가짜 채널") for cid in table.get(query, [])]

    return fake, seen


def test_discover_api_filter_none_is_relevance_video_search_without_date() -> None:
    """none 필터는 video · relevance · KR · ko · 50개로, publishedAfter 없이 부른다."""
    client, calls = _recording_client([_search_item(CH_A)])
    search = api_search_fn(client, NOW_DT)
    assert search("등산 브이로그", "none") == [(CH_A, "가짜 채널")]
    params = calls[0]
    assert params["type"] == ["video"]
    assert params["order"] == ["relevance"]
    assert params["regionCode"] == ["KR"]
    assert params["relevanceLanguage"] == ["ko"]
    assert params["maxResults"] == ["50"]
    assert "publishedAfter" not in params


def test_discover_api_filter_week_adds_published_after_seven_days() -> None:
    """week 필터는 같은 검색에 지금 − 7일 이후(publishedAfter)만 붙인다."""
    client, calls = _recording_client([])
    api_search_fn(client, NOW_DT)("등산 유튜버", "week")
    params = calls[0]
    assert params["type"] == ["video"]
    assert params["publishedAfter"] == ["2026-12-11T06:30:00Z"]
    assert params["maxResults"] == ["50"]


def test_discover_api_filter_channel_uses_channel_type_with_fifty() -> None:
    """channel 필터는 type=channel 로 50개를 부르고, 채널 id 만 받는다(이름은 비움)."""
    client, calls = _recording_client([{"id": {"channelId": CH_B}, "snippet": {}}])
    got = api_search_fn(client, NOW_DT)("산행 브이로그", "channel")
    assert got == [(CH_B, "")]
    params = calls[0]
    assert params["type"] == ["channel"]
    assert params["maxResults"] == ["50"]
    assert "publishedAfter" not in params


def test_discover_api_search_spends_one_hundred_units_per_call() -> None:
    """검색 한 번은 search.list 100유닛을 쓴다."""
    client, _ = _recording_client([])
    api_search_fn(client, NOW_DT)("등산", "none")
    assert client.budget.used == 100


def test_discover_collect_keys_candidates_by_channel_id_and_counts_hits_per_call() -> None:
    """같은 채널은 /channel/<id> 로 한 후보가 되고, 출현 수는 (검색어 × 필터) 호출 수로 센다."""
    fake, _ = _fake_search({"q1": [CH_A, CH_A], "q2": [CH_A, CH_B]})
    result = collect(["q1", "q2"], ["none"], fake, QuotaBudget(), reserve=0)
    by_href = {c.channel_href: c for c in result.candidates}
    assert set(by_href) == {f"/channel/{CH_A}", f"/channel/{CH_B}"}
    a = by_href[f"/channel/{CH_A}"]
    assert a.hits == 2  # q1 한 쪽에서 두 번 나와도 한 번으로 센다
    assert a.queries == ("q1", "q2")
    assert a.best_views == 0 and a.subscribers is None
    assert by_href[f"/channel/{CH_B}"].hits == 1


def test_discover_collect_reserve_guard_stops_before_exceeding_reserve() -> None:
    """남은 쿼터가 100 + 예약(reserve) 아래로 내려가기 전에 검색을 멈추고 미완료로 표시한다."""
    budget = QuotaBudget(daily_limit=10000, used=7300)  # 남음 2700
    fake, seen = _fake_search({"q1": [CH_A], "q2": [CH_B], "q3": [CH_A]}, spend=budget)
    result = collect(["q1", "q2", "q3"], ["none"], fake, budget, reserve=2500)
    assert len(seen) == 2  # 2700 → 2600 → 2500: 세 번째 검색은 하지 않는다
    assert result.calls == 2
    assert result.complete is False
    assert budget.remaining == 2500


def test_discover_collect_complete_when_budget_is_enough() -> None:
    """예산이 넉넉하면 모든 검색을 돌고 완료로 표시한다."""
    budget = QuotaBudget()
    fake, seen = _fake_search({"q1": [CH_A]}, spend=budget)
    result = collect(["q1"], ["none", "week", "channel"], fake, budget, reserve=2500)
    assert len(seen) == 3
    assert result.complete is True


def test_discover_collect_raises_when_every_call_fails() -> None:
    """모든 검색이 실패하면 DiscoverError 를 낸다."""

    def boom(query: str, filter_name: str) -> list[tuple[str, str]]:
        from pipeline.api.youtube import YouTubeApiError

        raise YouTubeApiError("가짜 실패")

    with pytest.raises(DiscoverError):
        collect(["q1"], ["none"], boom, QuotaBudget(), reserve=0)


def test_discover_shortlist_keeps_api_candidates_without_stats_sorted_by_hits() -> None:
    """구독자도 최고 조회수도 모르는 API 후보는 추림에서 버리지 않고 출현 수로 정렬한다."""
    fake, _ = _fake_search({"q1": [CH_A, CH_B], "q2": [CH_A]})
    cands = collect(["q1", "q2"], ["none"], fake, QuotaBudget(), reserve=0).candidates
    short = shortlist(cands)
    assert [c.channel_href for c in short] == [f"/channel/{CH_A}", f"/channel/{CH_B}"]


def test_discover_shortlist_views_threshold_still_applies_when_views_known() -> None:
    """조회수를 알고 문턱 아래면 여전히 버린다(구독자를 모르는 경우)."""
    from pipeline.discover import Candidate

    low = Candidate(f"/channel/{CH_A}", "a", 100, None, 3, ("q",))
    high = Candidate(f"/channel/{CH_B}", "b", 5000, None, 1, ("q",))
    assert [c.channel_href for c in shortlist([low, high])] == [f"/channel/{CH_B}"]


def test_discover_subscriber_floor_applies_after_resolve() -> None:
    """resolve 뒤 구독자 1000 명 미만이거나 숨긴 채널(None)은 뺀다."""
    from pipeline.discover import Candidate

    cand = Candidate(f"/channel/{CH_A}", "a", 0, None, 1, ("q",))

    def stats(cid: str, subs: int | None) -> ChannelStats:
        return ChannelStats(cid, "가짜 등산 채널", "", subs, 1, 1, "2020-01-01T00:00:00Z", "KR")

    pairs = [
        (cand, stats(CH_A, 999)),
        (cand, stats(CH_B, 1000)),
        (cand, stats("UC" + "c" * 22, None)),
    ]
    kept = apply_subscriber_floor(pairs)
    assert [s.channel_id for _, s in kept] == [CH_B]


def test_discover_resolve_channel_path_uses_id_lookup() -> None:
    """/channel/UC 후보는 channels.list id 조회로 확인된다."""
    client, _ = _recording_client([])
    from pipeline.discover import Candidate

    pairs = resolve([Candidate(f"/channel/{CH_B}", "b", 0, None, 1, ("q",))], client)
    assert [s.channel_id for _, s in pairs] == [CH_B]


def test_discover_admit_stores_source_api_search(tmp_path: pathlib.Path) -> None:
    """API 검색으로 들어온 채널은 source 가 api_search 로 저장된다."""
    from pipeline.discover import Candidate

    with Store(tmp_path / "t.sqlite") as store:
        stats = ChannelStats(CH_A, "가짜 등산 채널", "", 5000, 1, 1, "2020-01-01T00:00:00Z", "KR")
        counts = admit([(Candidate(f"/channel/{CH_A}", "g", 0, None, 1, ("q1",)), stats)], store, "hiking", NOW, UNSAFE)
        assert counts["new"] == 1
        row = store._conn.execute("SELECT source FROM channels WHERE channel_id = ?", (CH_A,)).fetchone()
        assert row[0] == "api_search"


def test_discover_stale_topics_missing_and_old_oldest_first(tmp_path: pathlib.Path) -> None:
    """7일 넘게 안 돈 주제와 한 번도 안 돈 주제만, 오래된 순(없음이 가장 먼저)으로 고른다."""
    with Store(tmp_path / "t.sqlite") as store:
        store.set_meta("discover_last:hiking", "2026-12-17T00:00:00Z")  # 최근 → 제외
        store.set_meta("discover_last:cinema", "2026-12-01T00:00:00Z")  # 17일 전
        store.set_meta("discover_last:travel", "2026-12-05T00:00:00Z")  # 13일 전
        got = stale_topics(["hiking", "cinema", "travel", "food"], store, NOW_DT)
        assert got == ["food", "cinema", "travel"]


def test_discover_topic_sets_last_only_when_complete(tmp_path: pathlib.Path) -> None:
    """끝까지 돌았을 때만 discover_last 를 남긴다. 예산 때문에 멈추면 남기지 않는다."""
    cfg = {"queries": ["q1"], "filters": ["none"]}
    with Store(tmp_path / "t.sqlite") as store:
        client, _ = _recording_client([])
        budget = QuotaBudget()
        fake, _ = _fake_search({"q1": [CH_A]}, spend=budget)
        done = discover_topic(store, client, budget, fake, "hiking", cfg, UNSAFE, [], NOW, 100, 2500, False)
        assert done is True
        assert store.get_meta("discover_last:hiking") == NOW

        tight = QuotaBudget(daily_limit=10000, used=9000)  # 남음 1000 < 100 + 2500
        fake2, seen2 = _fake_search({"q1": [CH_A]}, spend=tight)
        done2 = discover_topic(store, client, tight, fake2, "food", cfg, UNSAFE, [], NOW, 100, 2500, False)
        assert done2 is False
        assert seen2 == []
        assert store.get_meta("discover_last:food") is None


def test_discover_auto_picks_oldest_first_and_stops_at_guard(tmp_path: pathlib.Path) -> None:
    """--auto 는 오래된 주제부터 돌고, 예산 여유가 없어지면 멈춘다. 멈춘 주제는 완료로 치지 않는다."""
    topics = {
        "hiking": {"queries": ["q-hiking"], "filters": ["none"]},
        "cinema": {"queries": ["q-cinema"], "filters": ["none"]},
        "travel": {"queries": ["q-travel"], "filters": ["none"]},
    }
    budget = QuotaBudget(daily_limit=10000, used=0)
    with Store(tmp_path / "t.sqlite") as store:
        store.set_meta("discover_last:hiking", "2026-12-17T00:00:00Z")  # 최근 → 제외
        store.set_meta("discover_last:travel", "2026-12-01T00:00:00Z")  # 오래됨
        client, _ = _recording_client([])
        fake, seen = _fake_search({}, spend=budget)
        # 남은 쿼터가 예약 + 100 을 밑돌 때까지 돈다: 예약을 9,800 으로 잡으면 두 번째 검색 전에 멈춘다.
        # 예약 9,850 → 검색 전 기준 9,950. cinema 는 1회 검색(남음 9,900)으로 끝나고, travel 은 멈춘다.
        code = run_auto(store, client, budget, fake, topics, {}, UNSAFE, NOW, NOW_DT, 100, 9850)
        assert [q for q, _ in seen] == ["q-cinema"]
        assert store.get_meta("discover_last:cinema") == NOW  # 완료된 주제만 기록
        assert store.get_meta("discover_last:travel") == "2026-12-01T00:00:00Z"  # 멈춘 주제는 그대로
        assert code == 0


def test_discover_resolve_handle_and_channel_paths() -> None:
    """/@핸들 은 forHandle 로, /channel/UC 는 id 로 찾는다. 찾지 못하면 건너뛴다."""
    from pipeline.discover import Candidate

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


def _resolve_client(handler: Callable[[str, dict[str, list[str]]], dict[str, Any]]) -> tuple[YouTubeClient, list[str]]:
    """가짜 fetch 로 만든 YouTubeClient 와 호출 URL 기록."""
    urls: list[str] = []

    def fetch(url: str) -> dict[str, Any]:
        urls.append(url)
        parsed = urllib.parse.urlparse(url)
        endpoint = parsed.path.rsplit("/", 1)[-1]
        return handler(endpoint, urllib.parse.parse_qs(parsed.query))

    return YouTubeClient(FAKE_KEY, QuotaBudget(), fetch=fetch), urls


def test_discover_admit_counts_reasons_and_stores_clean_channel(tmp_path: pathlib.Path) -> None:
    """admit 은 사유별로 세고, 통과한 채널만 저장하며 소개의 연락처는 지운다."""
    from pipeline.discover import Candidate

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
