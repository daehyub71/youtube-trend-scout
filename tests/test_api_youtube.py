"""YouTubeClient 테스트 (T1-5). 실제 API 를 부르지 않는다 — 가짜 fetch 와 가짜 urlopen 만 쓴다."""

from __future__ import annotations

import io
import urllib.error
import urllib.parse
from collections.abc import Callable
from typing import Any, Self

import pytest

from pipeline.api import youtube as yt
from pipeline.api.quota import QuotaBudget, QuotaExceeded
from pipeline.api.youtube import (
    YouTubeApiError,
    YouTubeClient,
    long_playlist_id,
    parse_duration,
    uploads_playlist_id,
)

FAKE_KEY = "FAKE-KEY-0000-SHOULD-NOT-LEAK"
FAKE_CH = "UC" + "a" * 22


class FakeFetch:
    """URL 을 기록하고 엔드포인트별 응답을 돌려주는 가짜 fetch."""

    def __init__(
        self, handler: Callable[[str, dict[str, list[str]]], dict[str, Any]] | None = None
    ) -> None:
        self.urls: list[str] = []
        self._handler = handler or (lambda endpoint, params: {"items": []})

    def __call__(self, url: str) -> dict[str, Any]:
        self.urls.append(url)
        parsed = urllib.parse.urlparse(url)
        endpoint = parsed.path.rsplit("/", 1)[-1]
        params = urllib.parse.parse_qs(parsed.query)
        return self._handler(endpoint, params)


def _client(fetch: FakeFetch, limit: int = 10_000) -> tuple[YouTubeClient, QuotaBudget]:
    budget = QuotaBudget(daily_limit=limit)
    return YouTubeClient(FAKE_KEY, budget, fetch=fetch), budget


def _ids(params: dict[str, list[str]]) -> list[str]:
    return params["id"][0].split(",")


def _channel_item(cid: str, **stat_overrides: Any) -> dict[str, Any]:
    statistics: dict[str, Any] = {"subscriberCount": "1000", "viewCount": "5000", "videoCount": "10"}
    statistics.update(stat_overrides)
    return {
        "id": cid,
        "snippet": {"title": "가짜 채널", "description": "", "publishedAt": "2020-01-01T00:00:00Z",
                    "country": "KR"},
        "statistics": statistics,
    }


def test_youtube_fetch_channels_splits_50_per_call_and_spends_units() -> None:
    """채널 120개는 50개씩 3번 부르고 호출당 1유닛씩 쓴다."""
    ids = [f"UC{i:022d}" for i in range(120)]

    def handler(endpoint: str, params: dict[str, list[str]]) -> dict[str, Any]:
        return {"items": [_channel_item(c) for c in _ids(params)]}

    fetch = FakeFetch(handler)
    client, budget = _client(fetch)
    result = client.fetch_channels(ids)

    assert len(fetch.urls) == 3
    assert [len(_ids(urllib.parse.parse_qs(urllib.parse.urlparse(u).query))) for u in fetch.urls] == [
        50,
        50,
        20,
    ]
    assert budget.used == 3
    assert len(result) == 120
    assert result[0].subscribers == 1000
    assert result[0].view_count == 5000


def test_youtube_fetch_channels_hidden_subscribers_is_none() -> None:
    """구독자를 숨긴 채널은 subscribers 가 None 이다."""

    def handler(endpoint: str, params: dict[str, list[str]]) -> dict[str, Any]:
        return {"items": [_channel_item(FAKE_CH, hiddenSubscriberCount=True, subscriberCount="0")]}

    client, _ = _client(FakeFetch(handler))
    (stats,) = client.fetch_channels([FAKE_CH])
    assert stats.subscribers is None


def test_youtube_fetch_channels_empty_input_makes_no_call() -> None:
    """빈 목록이면 호출도 유닛 차감도 없다."""
    fetch = FakeFetch()
    client, budget = _client(fetch)
    assert client.fetch_channels([]) == []
    assert fetch.urls == []
    assert budget.used == 0


def test_youtube_spend_before_call_blocks_fetch_when_over_budget() -> None:
    """지출 전 확인: 한도를 넘는 호출은 fetch 를 부르지 않는다."""
    fetch = FakeFetch()
    client, budget = _client(fetch, limit=0)
    with pytest.raises(QuotaExceeded):
        client.fetch_channels([FAKE_CH])
    assert fetch.urls == []
    assert budget.used == 0


def test_youtube_search_channels_costs_100_units() -> None:
    """search.list 는 100유닛이고 채널 id 목록을 돌려준다."""

    def handler(endpoint: str, params: dict[str, list[str]]) -> dict[str, Any]:
        assert params["type"] == ["channel"]
        assert params["regionCode"] == ["KR"]
        assert params["relevanceLanguage"] == ["ko"]
        return {"items": [{"id": {"kind": "youtube#channel", "channelId": FAKE_CH}}]}

    fetch = FakeFetch(handler)
    client, budget = _client(fetch)
    assert client.search_channels("가짜 검색어") == [FAKE_CH]
    assert budget.used == 100


def test_youtube_fetch_playlist_ids_404_returns_empty() -> None:
    """재생목록이 없으면(404) 빈 목록이다."""

    def fetch(url: str) -> dict[str, Any]:
        raise YouTubeApiError("not found", status=404)

    client = YouTubeClient(FAKE_KEY, QuotaBudget(), fetch=fetch)
    assert client.fetch_playlist_video_ids("UULF" + "a" * 22) == []


def test_youtube_fetch_playlist_ids_other_error_propagates() -> None:
    """404 가 아닌 오류는 그대로 올린다."""

    def fetch(url: str) -> dict[str, Any]:
        raise YouTubeApiError("forbidden", status=403)

    client = YouTubeClient(FAKE_KEY, QuotaBudget(), fetch=fetch)
    with pytest.raises(YouTubeApiError):
        client.fetch_playlist_video_ids("UULF" + "a" * 22)


def test_youtube_fetch_playlist_ids_pages_until_max_items() -> None:
    """페이지당 50개씩 max_items 까지 받고, 페이지 호출마다 1유닛을 쓴다."""

    def handler(endpoint: str, params: dict[str, list[str]]) -> dict[str, Any]:
        page = int(params.get("pageToken", ["0"])[0] or 0)
        items = [{"contentDetails": {"videoId": f"v{page}-{i:02d}"}} for i in range(50)]
        body: dict[str, Any] = {"items": items}
        if page < 2:
            body["nextPageToken"] = str(page + 1)
        return body

    fetch = FakeFetch(handler)
    client, budget = _client(fetch)
    ids = client.fetch_playlist_video_ids("UULF" + "a" * 22, max_items=120)
    assert len(ids) == 120
    assert ids[0] == "v0-00"
    assert budget.used == 3


def test_youtube_fetch_videos_parses_fields_and_live_flags() -> None:
    """길이 파싱, 좋아요·댓글 없음은 None, 라이브 판정(liveStreamingDetails · liveBroadcastContent)."""
    items = {
        "v_regular": {
            "id": "v_regular",
            "snippet": {"channelId": FAKE_CH, "title": "가짜 일반", "publishedAt": "2026-12-01T00:00:00Z",
                        "liveBroadcastContent": "none"},
            "contentDetails": {"duration": "PT4M13S"},
            "statistics": {"viewCount": "1234"},
        },
        "v_stream": {
            "id": "v_stream",
            "snippet": {"channelId": FAKE_CH, "title": "가짜 라이브", "publishedAt": "2026-12-02T00:00:00Z",
                        "liveBroadcastContent": "none"},
            "contentDetails": {"duration": "PT1H"},
            "statistics": {"viewCount": "10", "likeCount": "3", "commentCount": "1"},
            "liveStreamingDetails": {"actualStartTime": "2026-12-02T00:00:00Z"},
        },
        "v_upcoming": {
            "id": "v_upcoming",
            "snippet": {"channelId": FAKE_CH, "title": "가짜 예정", "publishedAt": "2026-12-03T00:00:00Z",
                        "liveBroadcastContent": "upcoming"},
            "contentDetails": {"duration": "PT0S"},
            "statistics": {"viewCount": "0"},
        },
    }

    def handler(endpoint: str, params: dict[str, list[str]]) -> dict[str, Any]:
        return {"items": [items[v] for v in _ids(params)]}

    client, _ = _client(FakeFetch(handler))
    by_id = {v.video_id: v for v in client.fetch_videos(list(items))}

    assert by_id["v_regular"].duration_sec == 253
    assert by_id["v_regular"].views == 1234
    assert by_id["v_regular"].likes is None
    assert by_id["v_regular"].comments is None
    assert by_id["v_regular"].is_live is False
    assert by_id["v_stream"].is_live is False  # 지난 방송 다시보기는 라이브가 아니다
    assert by_id["v_stream"].was_stream is True
    assert by_id["v_stream"].likes == 3
    assert by_id["v_stream"].comments == 1
    assert by_id["v_upcoming"].is_live is True


def test_youtube_fetch_videos_splits_50_per_call() -> None:
    """영상 id 는 50개씩 나눠 부른다."""
    ids = [f"vid{i:04d}" for i in range(51)]
    fetch = FakeFetch()
    client, budget = _client(fetch)
    client.fetch_videos(ids)
    assert len(fetch.urls) == 2
    assert budget.used == 2


def test_youtube_http_fetch_error_hides_key_and_keeps_status(monkeypatch: pytest.MonkeyPatch) -> None:
    """HTTP 오류 메시지에 URL(키 포함)을 넣지 않고 상태 코드만 남긴다."""
    url = f"https://www.googleapis.com/youtube/v3/channels?key={FAKE_KEY}"

    def fake_urlopen(*args: Any, **kwargs: Any) -> Any:
        raise urllib.error.HTTPError(url, 403, "Forbidden", None, io.BytesIO(b""))

    monkeypatch.setattr(yt.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(YouTubeApiError) as info:
        yt.http_fetch(url)
    assert info.value.status == 403
    assert FAKE_KEY not in str(info.value)
    assert "403" in str(info.value)


def test_youtube_http_fetch_network_error_hides_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """네트워크 오류도 키를 메시지에 넣지 않는다."""
    url = f"https://www.googleapis.com/youtube/v3/channels?key={FAKE_KEY}"

    def fake_urlopen(*args: Any, **kwargs: Any) -> Any:
        raise urllib.error.URLError(f"timed out {url}")

    monkeypatch.setattr(yt.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(YouTubeApiError) as info:
        yt.http_fetch(url)
    assert FAKE_KEY not in str(info.value)


def test_youtube_client_error_path_does_not_leak_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """클라이언트 경유 호출의 오류 문구에도 키가 없다."""

    def fake_urlopen(request_url: str, *args: Any, **kwargs: Any) -> Any:
        raise urllib.error.HTTPError(request_url, 400, "Bad Request", None, io.BytesIO(b""))

    monkeypatch.setattr(yt.urllib.request, "urlopen", fake_urlopen)
    client = YouTubeClient(FAKE_KEY, QuotaBudget(), fetch=yt.http_fetch)
    with pytest.raises(YouTubeApiError) as info:
        client.fetch_channels([FAKE_CH])
    assert FAKE_KEY not in str(info.value)
    assert FAKE_KEY not in repr(info.value)


def test_youtube_http_fetch_returns_parsed_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """성공하면 JSON 을 dict 로 돌려준다."""

    class FakeResponse(io.BytesIO):
        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            return None

    monkeypatch.setattr(
        yt.urllib.request,
        "urlopen",
        lambda *a, **k: FakeResponse(b'{"items": [{"id": "x"}]}'),
    )
    assert yt.http_fetch("https://example.invalid/") == {"items": [{"id": "x"}]}


@pytest.mark.parametrize(
    ("text", "seconds"),
    [
        ("PT1H2M3S", 3723),
        ("PT45S", 45),
        ("P1DT2H", 93600),
        ("P0D", 0),
        ("PT4M13S", 253),
        ("PT0S", 0),
        ("garbage", 0),
        ("", 0),
    ],
)
def test_youtube_parse_duration_table(text: str, seconds: int) -> None:
    """ISO 8601 길이를 초로 바꾸고, 이상한 값은 0이다."""
    assert parse_duration(text) == seconds


def test_youtube_long_playlist_id_converts_uc_to_uulf() -> None:
    """UC… 채널 id 는 긴 영상 재생목록 UULF… 로 바뀐다."""
    assert long_playlist_id(FAKE_CH) == "UULF" + "a" * 22


def test_youtube_uploads_playlist_id_converts_uc_to_uu() -> None:
    """UC… 채널 id 는 업로드 재생목록 UU… 로 바뀐다."""
    assert uploads_playlist_id(FAKE_CH) == "UU" + "a" * 22


@pytest.mark.parametrize("bad", ["", "XX123", "uc123"])
def test_youtube_playlist_id_rejects_non_uc(bad: str) -> None:
    """UC 로 시작하지 않으면 ValueError."""
    with pytest.raises(ValueError):
        long_playlist_id(bad)
    with pytest.raises(ValueError):
        uploads_playlist_id(bad)


def test_youtube_fetch_all_upload_ids_follows_next_page_token() -> None:
    """업로드 목록은 nextPageToken 을 따라 끝까지 받고, 페이지당 1유닛을 쓴다."""
    pages = {
        None: {"items": [{"contentDetails": {"videoId": f"v{i:03d}"}} for i in range(50)],
               "nextPageToken": "T1"},
        "T1": {"items": [{"contentDetails": {"videoId": f"v{i:03d}"}} for i in range(50, 70)]},
    }

    def handler(endpoint: str, params: dict[str, list[str]]) -> dict[str, Any]:
        assert endpoint == "playlistItems"
        assert params["playlistId"] == ["UU" + FAKE_CH[2:]]
        return pages[params.get("pageToken", [None])[0]]

    fetch = FakeFetch(handler)
    client, budget = _client(fetch)
    ids = client.fetch_all_upload_ids(FAKE_CH)
    assert len(ids) == 70
    assert ids[-1] == "v069"
    assert budget.used == 2
    assert "pageToken=T1" in fetch.urls[1]


def test_youtube_fetch_all_upload_ids_stops_at_max_items() -> None:
    """max_items 에 닿으면 더 부르지 않는다."""
    calls: list[str] = []

    def handler(endpoint: str, params: dict[str, list[str]]) -> dict[str, Any]:
        calls.append(endpoint)
        n = len(calls)
        return {
            "items": [{"contentDetails": {"videoId": f"p{n}-{i}"}} for i in range(50)],
            "nextPageToken": f"T{n + 1}",
        }

    client, budget = _client(FakeFetch(handler))
    ids = client.fetch_all_upload_ids(FAKE_CH, max_items=120)
    assert len(ids) == 120
    assert len(calls) == 3
    assert budget.used == 3


def test_youtube_fetch_all_upload_ids_empty_when_playlist_missing() -> None:
    """재생목록이 없으면(404) 빈 목록."""

    def handler(endpoint: str, params: dict[str, list[str]]) -> dict[str, Any]:
        raise YouTubeApiError("YouTube API HTTP 404: Not Found", status=404)

    client, _ = _client(FakeFetch(handler))
    assert client.fetch_all_upload_ids(FAKE_CH) == []


def test_youtube_search_recent_video_channels_dedupes_in_order() -> None:
    """최근 영상 검색은 search.list(type=video, 100유닛)이고, 채널 id 를 중복 없이 순서대로 준다."""
    other = "UC" + "b" * 22

    def handler(endpoint: str, params: dict[str, list[str]]) -> dict[str, Any]:
        assert params["type"] == ["video"]
        assert params["regionCode"] == ["KR"]
        assert params["relevanceLanguage"] == ["ko"]
        assert params["publishedAfter"] == ["2026-09-17T00:00:00Z"]
        assert params["q"] == ["가짜 검색어"]
        return {
            "items": [
                {"id": {"kind": "youtube#video", "videoId": "v1"},
                 "snippet": {"channelId": FAKE_CH}},
                {"id": {"kind": "youtube#video", "videoId": "v2"},
                 "snippet": {"channelId": other}},
                {"id": {"kind": "youtube#video", "videoId": "v3"},
                 "snippet": {"channelId": FAKE_CH}},
            ]
        }

    client, budget = _client(FakeFetch(handler))
    got = client.search_recent_video_channels("가짜 검색어", "2026-09-17T00:00:00Z")
    assert got == [FAKE_CH, other]
    assert budget.used == 100
