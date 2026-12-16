"""스냅샷 단계 테스트 (T1-8). 실제 API 는 부르지 않는다 — 가짜 fetch 만 쓴다."""

from __future__ import annotations

import pathlib
import urllib.parse
from collections.abc import Callable
from typing import Any

from pipeline.api.quota import QuotaBudget
from pipeline.api.youtube import YouTubeApiError, YouTubeClient
from pipeline.models import ChannelMetrics, ChannelStats
from pipeline.snapshot import ranking_table, run, snapshot_channel
from pipeline.store import Store

FAKE_KEY = "FAKE-KEY-SNAPSHOT-SHOULD-NOT-LEAK"
CH_A = "UC" + "a" * 22
CH_B = "UC" + "b" * 22
ASOF = "2026-12-15T00:00:00Z"
NOW = "2026-12-01T00:00:00Z"

Handler = Callable[[str, dict[str, list[str]]], dict[str, Any]]


def make_client(handler: Handler, limit: int = 10_000) -> YouTubeClient:
    """가짜 fetch 를 쓰는 클라이언트."""

    def fetch(url: str) -> dict[str, Any]:
        parsed = urllib.parse.urlparse(url)
        endpoint = parsed.path.rsplit("/", 1)[-1]
        return handler(endpoint, urllib.parse.parse_qs(parsed.query))

    return YouTubeClient(FAKE_KEY, QuotaBudget(daily_limit=limit), fetch=fetch)


def playlist_items(ids: list[str]) -> dict[str, Any]:
    """playlistItems 응답 모양."""
    return {"items": [{"contentDetails": {"videoId": i}} for i in ids]}


def video_item(vid: str, channel: str, dur: str, views: str, published: str) -> dict[str, Any]:
    """videos.list 응답 한 건 모양."""
    return {
        "id": vid,
        "snippet": {"channelId": channel, "title": "가짜 영상", "publishedAt": published,
                    "liveBroadcastContent": "none"},
        "contentDetails": {"duration": dur},
        "statistics": {"viewCount": views},
    }


def stats(cid: str, subs: int | None = 1000) -> ChannelStats:
    """가짜 채널 통계."""
    return ChannelStats(cid, "가짜 채널", "", subs, 1, 1, "2020-01-01T00:00:00Z", "KR")


def test_snapshot_uses_long_playlist_when_present() -> None:
    """긴 영상 재생목록이 있으면 15개만 받고, 그 목록으로 쇼츠를 가린다."""
    calls: list[tuple[str, dict[str, list[str]]]] = []

    def handler(endpoint: str, params: dict[str, list[str]]) -> dict[str, Any]:
        calls.append((endpoint, params))
        if endpoint == "playlistItems":
            return playlist_items(["v1", "v2"])
        return {"items": [
            video_item("v1", CH_A, "PT10M", "1000", "2026-12-10T00:00:00Z"),
            video_item("v2", CH_A, "PT10M", "3000", "2026-12-09T00:00:00Z"),
        ]}

    videos, metrics = snapshot_channel(CH_A, stats(CH_A), make_client(handler), ASOF)
    playlist_calls = [p for e, p in calls if e == "playlistItems"]
    assert len(playlist_calls) == 1
    assert playlist_calls[0]["playlistId"] == ["UULF" + CH_A[2:]]
    assert playlist_calls[0]["maxResults"] == ["15"]
    video_calls = [p for e, p in calls if e == "videos"]
    assert video_calls[0]["id"] == ["v1,v2"]
    assert len(videos) == 2
    assert metrics.avg_views_recent == 2000
    assert metrics.n_used == 2


def test_snapshot_falls_back_to_uploads_with_180s_rule_when_long_playlist_missing() -> None:
    """긴 영상 재생목록이 없으면(404) 업로드 목록 50개를 받아 180초 기준으로 가린다."""
    seen_playlists: list[str] = []

    def handler(endpoint: str, params: dict[str, list[str]]) -> dict[str, Any]:
        if endpoint == "playlistItems":
            pid = params["playlistId"][0]
            seen_playlists.append(pid)
            if pid.startswith("UULF"):
                raise YouTubeApiError("없음", status=404)
            assert params["maxResults"] == ["50"]
            return playlist_items(["long1", "short1"])
        return {"items": [
            video_item("long1", CH_A, "PT5M", "5000", "2026-12-10T00:00:00Z"),
            video_item("short1", CH_A, "PT50S", "99999", "2026-12-11T00:00:00Z"),
        ]}

    _, metrics = snapshot_channel(CH_A, stats(CH_A), make_client(handler), ASOF)
    assert seen_playlists == ["UULF" + CH_A[2:], "UU" + CH_A[2:]]
    assert metrics.long_count == 1
    assert metrics.short_count == 1
    assert metrics.avg_views_recent == 5000


def test_snapshot_falls_back_when_long_playlist_is_empty() -> None:
    """긴 영상 재생목록이 비어 있어도 업로드 목록으로 간다."""
    seen: list[str] = []

    def handler(endpoint: str, params: dict[str, list[str]]) -> dict[str, Any]:
        if endpoint == "playlistItems":
            seen.append(params["playlistId"][0])
            return playlist_items([]) if params["playlistId"][0].startswith("UULF") else playlist_items(["v1"])
        return {"items": [video_item("v1", CH_A, "PT10M", "100", "2026-12-10T00:00:00Z")]}

    _, metrics = snapshot_channel(CH_A, stats(CH_A), make_client(handler), ASOF)
    assert seen == ["UULF" + CH_A[2:], "UU" + CH_A[2:]]
    assert metrics.n_used == 1


def _run_handler(fail_channel: str | None = None) -> Handler:
    """채널 목록 · 재생목록 · 영상 응답을 한꺼번에 돌려주는 가짜."""

    def handler(endpoint: str, params: dict[str, list[str]]) -> dict[str, Any]:
        if endpoint == "channels":
            return {"items": [
                {"id": cid, "snippet": {"title": "가짜", "description": "", "publishedAt": "2020-01-01T00:00:00Z"},
                 "statistics": {"subscriberCount": "2000", "viewCount": "1", "videoCount": "1"}}
                for cid in params["id"][0].split(",")
            ]}
        if endpoint == "playlistItems":
            pid = params["playlistId"][0]
            if fail_channel and fail_channel[2:] in pid:
                raise YouTubeApiError("서버 오류", status=500)
            return playlist_items(["v" + pid[-4:]])
        ids = params["id"][0].split(",")
        return {"items": [video_item(i, CH_B, "PT10M", "400", "2026-12-10T00:00:00Z") for i in ids]}

    return handler


def test_snapshot_run_skips_failed_channel_and_saves_the_rest(tmp_path: pathlib.Path) -> None:
    """한 채널이 API 오류면 건너뛰고 세며, 나머지 채널은 저장한다."""
    with Store(tmp_path / "s.sqlite") as store:
        store.link_topic(CH_A, "hiking", "q", NOW)
        store.link_topic(CH_B, "hiking", "q", NOW)
        client = make_client(_run_handler(fail_channel=CH_A))
        summary = run("hiking", store, client, NOW)
        assert summary["failed"] == 1
        assert summary["channels"] == 1
        assert store.latest_metrics(CH_A) is None
        assert store.latest_metrics(CH_B) is not None


def test_snapshot_run_stops_at_quota_and_keeps_saved_work(tmp_path: pathlib.Path) -> None:
    """쿼터가 넘치면 멈추고, 그때까지 받은 채널은 저장돼 있다."""
    with Store(tmp_path / "s.sqlite") as store:
        store.link_topic(CH_A, "hiking", "q", NOW)
        store.link_topic(CH_B, "hiking", "q", NOW)
        # 채널 목록 1 + A(재생목록 1 + 영상 1) = 3 → B 재생목록부터 초과
        client = make_client(_run_handler(), limit=3)
        summary = run("hiking", store, client, NOW)
        assert summary["channels"] == 1
        assert summary["units"] == 3
        assert store.latest_metrics(CH_A) is not None
        assert store.latest_metrics(CH_B) is None


def test_snapshot_run_purges_snapshots_older_than_30_days(tmp_path: pathlib.Path) -> None:
    """실행 끝에 30일 전 이전 스냅샷을 지우고, 기준 시각 당일 값은 남긴다."""
    with Store(tmp_path / "s.sqlite") as store:
        store.add_channel_snapshot(stats(CH_A), "2026-10-31T23:59:59Z")  # 기준 이전 → 삭제
        store.add_channel_snapshot(stats(CH_B), "2026-11-01T00:00:00Z")  # 기준 시각 → 유지
        summary = run("hiking", store, make_client(_run_handler()), NOW)
        assert summary["purged"] == 1
        # 기준 시각 당일 값은 남아 같은 실행을 다시 돌려도 한 줄만 지워진다
        assert run("hiking", store, make_client(_run_handler()), NOW)["purged"] == 0


def _metrics(cid: str, avg: int | None) -> ChannelMetrics:
    return ChannelMetrics(
        channel_id=cid, asof=ASOF, avg_views_recent=avg, n_used=0 if avg is None else 1, total_views_recent=avg
    )


def test_snapshot_ranking_table_orders_and_marks_close_calls(tmp_path: pathlib.Path) -> None:
    """평균 내림차순 순위, None 은 맨 뒤, 1% 차이 이웃은 close_call 로 표시한다."""
    cids = {"top": "UC" + "1" * 22, "close": "UC" + "2" * 22, "far": "UC" + "3" * 22, "none": "UC" + "4" * 22}
    with Store(tmp_path / "s.sqlite") as store:
        for key, cid in cids.items():
            store.upsert_channel(cid, f"가짜 {key}", "", "", "test", NOW)
            store.add_channel_snapshot(stats(cid, subs=2000), NOW)
            store.link_topic(cid, "hiking", "q", NOW)
        store.save_metrics(_metrics(cids["top"], 1000))
        store.save_metrics(_metrics(cids["close"], 990))
        store.save_metrics(_metrics(cids["far"], 500))
        store.save_metrics(_metrics(cids["none"], None))
        rows = ranking_table("hiking", store)
    assert [r["channel_id"] for r in rows] == [cids["top"], cids["close"], cids["far"], cids["none"]]
    assert [r["rank"] for r in rows] == [1, 2, 3, 4]
    assert [r["close_call"] for r in rows] == [True, True, False, False]
    assert rows[0]["title"] == "가짜 top"
    assert rows[0]["subscribers"] == 2000
    assert rows[0]["avg_views_recent"] == 1000


def test_snapshot_ranking_table_skips_channels_without_metrics(tmp_path: pathlib.Path) -> None:
    """지표가 없는 채널은 순위표에 없다."""
    with Store(tmp_path / "s.sqlite") as store:
        store.link_topic(CH_A, "hiking", "q", NOW)
        assert ranking_table("hiking", store) == []
