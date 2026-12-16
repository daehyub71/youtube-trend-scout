"""라이브 판정 규칙 테스트 (A) — is_live · was_stream 분리, 순위 집계 반영, 옛 DB 이행. 가짜 자료만 쓴다."""

from __future__ import annotations

import pathlib
import sqlite3
from typing import Any

from pipeline.api.quota import QuotaBudget
from pipeline.api.youtube import YouTubeClient
from pipeline.metrics import compute_metrics, select_regular
from pipeline.models import ChannelStats, VideoStats
from pipeline.store import Store

CH = "UC" + "l" * 22
ASOF = "2026-12-15T00:00:00Z"


def _v(vid: str, *, dur: int = 900, live: bool = False, stream: bool = False) -> VideoStats:
    return VideoStats(vid, CH, "가짜 영상", "2026-12-01T00:00:00Z", dur, 100, None, None, live, stream)


def _stats() -> ChannelStats:
    return ChannelStats(CH, "가짜 채널", "", 1000, 0, 0, "2020-01-01T00:00:00Z", "")


def test_live_select_regular_always_excludes_live() -> None:
    """라이브(예정 · 진행)는 긴 영상 재생목록에 있어도 일반 영상이 아니다."""
    assert select_regular([_v("a", live=True)], ["a"]) == []
    assert select_regular([_v("a", live=True)], None) == []


def test_live_was_stream_kept_when_in_long_playlist() -> None:
    """긴 영상 재생목록에 든 지난 방송 다시보기는 최초 공개 영상으로 본다."""
    assert [v.video_id for v in select_regular([_v("s", stream=True)], ["s"])] == ["s"]


def test_live_was_stream_excluded_in_duration_mode() -> None:
    """재생목록이 없어 길이 기준을 쓸 때는 지난 방송을 뺀다."""
    assert select_regular([_v("s", stream=True)], None) == []


def test_live_short_count_ignores_streams() -> None:
    """지난 방송은 쇼츠 수에도 넣지 않는다."""
    m = compute_metrics(_stats(), [_v("s", stream=True), _v("sh", dur=30)], None, ASOF)
    assert m.short_count == 1


def _item(vid: str, content: str, stream: bool) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": vid,
        "snippet": {"channelId": CH, "title": "가짜", "publishedAt": "2026-12-01T00:00:00Z",
                    "liveBroadcastContent": content},
        "contentDetails": {"duration": "PT15M"},
        "statistics": {"viewCount": "5"},
    }
    if stream:
        item["liveStreamingDetails"] = {"actualStartTime": "2026-11-30T00:00:00Z"}
    return item


def test_live_fetch_videos_sets_is_live_and_was_stream_separately() -> None:
    """is_live 는 live · upcoming 일 때만, was_stream 은 liveStreamingDetails 가 있을 때."""
    items = [
        _item("reg", "none", False),
        _item("old", "none", True),
        _item("now", "live", True),
        _item("soon", "upcoming", False),
    ]

    def fetch(url: str) -> dict[str, Any]:
        return {"items": items}

    client = YouTubeClient("FAKE-KEY-LIVE", QuotaBudget(), fetch=fetch)
    by_id = {v.video_id: v for v in client.fetch_videos(["reg", "old", "now", "soon"])}
    assert (by_id["reg"].is_live, by_id["reg"].was_stream) == (False, False)
    assert (by_id["old"].is_live, by_id["old"].was_stream) == (False, True)
    assert (by_id["now"].is_live, by_id["now"].was_stream) == (True, True)
    assert (by_id["soon"].is_live, by_id["soon"].was_stream) == (True, False)


def test_live_store_adds_was_stream_column_to_old_db(tmp_path: pathlib.Path) -> None:
    """was_stream 열이 없던 옛 DB 도 열어 쓸 수 있고, 두 번 열어도 같다."""
    path = tmp_path / "old.sqlite"
    con = sqlite3.connect(str(path))
    con.executescript(
        "CREATE TABLE video_snapshots (video_id TEXT NOT NULL, channel_id TEXT NOT NULL, "
        "taken_at TEXT NOT NULL, title TEXT NOT NULL, published_at TEXT NOT NULL, "
        "duration_sec INTEGER NOT NULL, views INTEGER NOT NULL, likes INTEGER, comments INTEGER, "
        "is_live INTEGER NOT NULL, PRIMARY KEY (video_id, taken_at));"
        f"INSERT INTO video_snapshots VALUES ('o1', '{CH}', '2026-12-01T00:00:00Z', '옛', "
        "'2026-11-01T00:00:00Z', 600, 5, NULL, NULL, 0);"
    )
    con.commit()
    con.close()
    with Store(path) as store:
        store.add_video_snapshots([_v("n1", stream=True)], "2026-12-02T00:00:00Z")
    with Store(path):
        pass  # 두 번째 열기도 오류 없이
    con = sqlite3.connect(str(path))
    cols = [r[1] for r in con.execute("PRAGMA table_info(video_snapshots)")]
    flags = dict(con.execute("SELECT video_id, was_stream FROM video_snapshots").fetchall())
    con.close()
    assert "was_stream" in cols
    assert flags == {"o1": 0, "n1": 1}
