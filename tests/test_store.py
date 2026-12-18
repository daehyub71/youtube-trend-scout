"""pipeline.store.Store 테스트 — 저장소 표 · 차단 목록 · 30일 삭제 경계.

가짜 자료만 쓴다(실제 채널 이름 · 실제 ID 금지).
"""

from __future__ import annotations

import pathlib

import pytest

from pipeline.models import ChannelMetrics, ChannelStats, VideoStats
from pipeline.store import Store

CH_A = "UCfakeAAAAAAAAAAAAAAAAAA"
CH_B = "UCfakeBBBBBBBBBBBBBBBBBB"
CH_C = "UCfakeCCCCCCCCCCCCCCCCCC"
NOW = "2026-12-01T00:00:00Z"


@pytest.fixture
def store(tmp_path: pathlib.Path) -> Store:
    """tmp 경로에 새 저장소를 열어 준다."""
    s = Store(tmp_path / "test.sqlite")
    yield s
    s.close()


def _video(video_id: str, views: int) -> VideoStats:
    """가짜 영상 한 건을 만든다."""
    return VideoStats(
        video_id=video_id,
        channel_id=CH_A,
        title="가짜 영상",
        published_at="2026-11-30T00:00:00Z",
        duration_sec=600,
        views=views,
        likes=10,
        comments=None,
        is_live=False,
    )


def _channel_stats(subscribers: int | None) -> ChannelStats:
    """가짜 채널 통계 한 건을 만든다."""
    return ChannelStats(
        channel_id=CH_A,
        title="가짜 채널 A",
        description="",
        subscribers=subscribers,
        view_count=1000,
        video_count=20,
        published_at="2020-01-01T00:00:00Z",
        country="",
    )


def test_store_upsert_channel_new_returns_true(store: Store) -> None:
    """처음 보는 채널이면 True 를 돌려준다."""
    assert store.upsert_channel(CH_A, "가짜 채널 A", "@fakea", "소개 A", "ego", NOW) is True


def test_store_upsert_channel_existing_returns_false_and_keeps_first_seen(store: Store) -> None:
    """기존 채널이면 False 를 돌려주고, first_seen 은 유지하며 last_seen · 제목 · 소개만 갱신한다."""
    store.upsert_channel(CH_A, "가짜 채널 A", "@fakea", "소개 A", "ego", "2026-12-01T00:00:00Z")

    again = store.upsert_channel(
        CH_A, "가짜 채널 A2", "@fakea", "소개 A2", "api", "2026-12-05T00:00:00Z"
    )

    assert again is False
    row = store._conn.execute(
        "SELECT title, description, first_seen, last_seen FROM channels WHERE channel_id=?",
        (CH_A,),
    ).fetchone()
    assert row == ("가짜 채널 A2", "소개 A2", "2026-12-01T00:00:00Z", "2026-12-05T00:00:00Z")


def test_store_link_topic_ignores_duplicate(store: Store) -> None:
    """같은 채널·주제 연결을 두 번 넣어도 한 줄만 남는다."""
    store.link_topic(CH_A, "등산", "여성 등산", NOW)
    store.link_topic(CH_A, "등산", "여성 등산", "2026-12-02T00:00:00Z")

    count = store._conn.execute(
        "SELECT COUNT(*) FROM channel_topics WHERE channel_id=? AND topic=?", (CH_A, "등산")
    ).fetchone()[0]
    assert count == 1


def test_store_channel_snapshot_same_key_overwrites(store: Store) -> None:
    """같은 채널·같은 시각 스냅샷은 덮어쓴다."""
    store.add_channel_snapshot(_channel_stats(100), "2026-12-01T06:30:00Z")
    store.add_channel_snapshot(_channel_stats(250), "2026-12-01T06:30:00Z")

    rows = store._conn.execute(
        "SELECT subscribers FROM channel_snapshots WHERE channel_id=?", (CH_A,)
    ).fetchall()
    assert rows == [(250,)]


def test_store_video_snapshots_same_key_overwrites(store: Store) -> None:
    """같은 영상·같은 시각 스냅샷은 덮어쓰고, 다른 시각은 따로 쌓인다."""
    store.add_video_snapshots([_video("vidA0000001", 100)], "2026-12-01T06:30:00Z")
    store.add_video_snapshots([_video("vidA0000001", 180)], "2026-12-01T06:30:00Z")
    store.add_video_snapshots([_video("vidA0000001", 300)], "2026-12-02T06:30:00Z")

    rows = store._conn.execute(
        "SELECT taken_at, views FROM video_snapshots WHERE video_id=? ORDER BY taken_at",
        ("vidA0000001",),
    ).fetchall()
    assert rows == [("2026-12-01T06:30:00Z", 180), ("2026-12-02T06:30:00Z", 300)]


def test_store_metrics_roundtrip_with_video_ids(store: Store) -> None:
    """지표를 저장했다가 다시 읽으면 값과 video_ids 목록이 그대로 돌아온다."""
    m = ChannelMetrics(
        channel_id=CH_A,
        asof="2026-12-01T06:30:00Z",
        avg_views_recent=1234,
        n_used=3,
        video_ids=["vidA0000001", "vidA0000002", "vidA0000003"],
        efficiency=0.5,
        upload_interval_days=7.0,
        top_video_id="vidA0000001",
        top_video_views=2000,
        last_upload_at="2026-11-30T00:00:00Z",
        long_count=5,
        short_count=2,
    )
    store.save_metrics(m)

    assert store.latest_metrics(CH_A) == m


def test_store_latest_metrics_returns_most_recent_asof(store: Store) -> None:
    """asof 가 가장 최근인 지표를 돌려준다."""
    old = ChannelMetrics(channel_id=CH_A, asof="2026-11-01T00:00:00Z", avg_views_recent=1, n_used=1)
    new = ChannelMetrics(channel_id=CH_A, asof="2026-12-01T00:00:00Z", avg_views_recent=2, n_used=1)
    store.save_metrics(new)
    store.save_metrics(old)

    result = store.latest_metrics(CH_A)

    assert result is not None
    assert result.asof == "2026-12-01T00:00:00Z"
    assert result.avg_views_recent == 2


def test_store_latest_metrics_missing_returns_none(store: Store) -> None:
    """지표가 없는 채널은 None 을 돌려준다."""
    assert store.latest_metrics(CH_C) is None


def test_store_channels_for_topic_excludes_blocked_and_sorts(store: Store) -> None:
    """주제 채널은 channel_id 순으로 나오고, 차단된 채널은 빠진다."""
    store.link_topic(CH_B, "등산", "q", NOW)
    store.link_topic(CH_A, "등산", "q", NOW)
    store.link_topic(CH_C, "등산", "q", NOW)
    store.link_topic(CH_A, "요리", "q", NOW)
    store.block(CH_C, "광고", NOW)

    assert store.channels_for_topic("등산") == [CH_A, CH_B]
    assert store.channels_for_topic("요리") == [CH_A]
    assert store.channels_for_topic("없는주제") == []


def test_store_block_and_is_blocked(store: Store) -> None:
    """차단 전에는 False, 차단 후에는 True 다."""
    assert store.is_blocked(CH_A) is False
    store.block(CH_A, "테스트 사유", NOW)
    assert store.is_blocked(CH_A) is True


def test_store_purge_older_than_boundary_keeps_equal_cutoff(store: Store) -> None:
    """cutoff 보다 이전 줄만 지우고, cutoff 와 같은 시각은 남긴다. 표별 지운 수를 돌려준다."""
    cutoff = "2026-11-01T00:00:00Z"
    store.add_channel_snapshot(_channel_stats(10), "2026-10-31T23:59:59Z")  # 지움
    store.add_channel_snapshot(_channel_stats(20), cutoff)  # 남음
    store.add_video_snapshots([_video("vidOld0001", 1)], "2026-10-01T00:00:00Z")  # 지움
    store.add_video_snapshots([_video("vidNew0001", 2)], cutoff)  # 남음
    store.add_video_snapshots([_video("vidNew0002", 3)], "2026-12-01T00:00:00Z")  # 남음

    removed = store.purge_older_than(cutoff)

    assert removed == {"channel_snapshots": 1, "video_snapshots": 1, "channel_text": 0}
    channel_times = store._conn.execute("SELECT taken_at FROM channel_snapshots").fetchall()
    assert channel_times == [(cutoff,)]
    video_ids = sorted(
        r[0] for r in store._conn.execute("SELECT video_id FROM video_snapshots").fetchall()
    )
    assert video_ids == ["vidNew0001", "vidNew0002"]


def test_store_purge_blanks_stale_channel_text(store: Store) -> None:
    """cutoff 보다 오래 갱신 안 된 채널은 제목 · 소개를 비우고 줄은 남긴다."""
    store.upsert_channel(CH_A, "가짜 채널 A", "", "가짜 소개 A", "api", "2026-10-01T00:00:00Z")

    store.purge_older_than("2026-11-01T00:00:00Z")

    row = store._conn.execute(
        "SELECT channel_id, title, description FROM channels WHERE channel_id = ?", (CH_A,)
    ).fetchone()
    assert row == (CH_A, "", "")


def test_store_purge_keeps_fresh_channel_text(store: Store) -> None:
    """cutoff 이후에 갱신된 채널은 제목 · 소개를 그대로 둔다."""
    store.upsert_channel(CH_B, "가짜 채널 B", "", "가짜 소개 B", "api", "2026-12-01T00:00:00Z")

    result = store.purge_older_than("2026-11-01T00:00:00Z")

    row = store._conn.execute(
        "SELECT title, description FROM channels WHERE channel_id = ?", (CH_B,)
    ).fetchone()
    assert row == ("가짜 채널 B", "가짜 소개 B")
    assert result["channel_text"] == 0


def test_store_purge_channel_text_count_only_nonempty(store: Store) -> None:
    """channel_text 는 실제로 글이 있던 채널만 센다. 이미 빈 채널은 세지 않는다."""
    store.upsert_channel(CH_A, "가짜 채널 A", "", "가짜 소개 A", "api", "2026-10-01T00:00:00Z")
    store.upsert_channel(CH_C, "", "", "", "api", "2026-10-01T00:00:00Z")

    result = store.purge_older_than("2026-11-01T00:00:00Z")

    assert result["channel_text"] == 1
    again = store.purge_older_than("2026-11-01T00:00:00Z")
    assert again["channel_text"] == 0


def test_store_purge_does_not_touch_metrics(store: Store) -> None:
    """30일 삭제는 metrics 표를 지우지 않는다."""
    store.save_metrics(
        ChannelMetrics(channel_id=CH_A, asof="2026-01-01T00:00:00Z", avg_views_recent=5, n_used=1)
    )

    store.purge_older_than("2026-12-31T00:00:00Z")

    assert store.latest_metrics(CH_A) is not None


def test_store_context_manager_closes(tmp_path: pathlib.Path) -> None:
    """컨텍스트 관리자로 열면 블록을 나올 때 닫힌다."""
    path = tmp_path / "cm.sqlite"
    with Store(path) as s:
        s.block(CH_A, "x", NOW)

    with Store(path) as s2:
        assert s2.is_blocked(CH_A) is True


def test_store_default_path_uses_cache_dir(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """path 를 주지 않으면 cache_dir() 아래 db.sqlite 를 쓴다."""
    monkeypatch.setenv("YTS_CACHE_DIR", str(tmp_path / "cache"))

    with Store() as s:
        s.block(CH_A, "x", NOW)

    assert (tmp_path / "cache" / "db.sqlite").is_file()


def test_store_graduate_hides_channel_by_default(store: Store) -> None:
    """졸업한 채널은 기본 목록에서 빠지고, include_graduated 로 다시 나온다."""
    store.link_topic(CH_A, "등산", "q", NOW)
    store.link_topic(CH_B, "등산", "q", NOW)
    store.graduate(CH_A, "등산", "stale", NOW)

    assert store.channels_for_topic("등산") == [CH_B]
    assert store.channels_for_topic("등산", include_graduated=True) == [CH_A, CH_B]


def test_store_graduate_is_per_topic(store: Store) -> None:
    """졸업은 주제별이다. 다른 주제의 연결에는 영향이 없다."""
    store.link_topic(CH_A, "등산", "q", NOW)
    store.link_topic(CH_A, "요리", "q", NOW)
    store.graduate(CH_A, "등산", "over_cap", NOW)

    assert store.channels_for_topic("등산") == []
    assert store.channels_for_topic("요리") == [CH_A]


def test_store_graduated_for_topic_returns_reasons(store: Store) -> None:
    """graduated_for_topic 은 channel_id → 사유 사전을 돌려준다."""
    store.graduate(CH_A, "등산", "stale", NOW)
    store.graduate(CH_B, "등산", "excluded", NOW)
    store.graduate(CH_C, "요리", "stale", NOW)

    assert store.graduated_for_topic("등산") == {CH_A: "stale", CH_B: "excluded"}
    assert store.graduated_for_topic("없는주제") == {}


def test_store_clear_graduation_restores_channel(store: Store) -> None:
    """졸업을 지우면 채널이 다시 주제 목록에 나온다."""
    store.link_topic(CH_A, "등산", "q", NOW)
    store.graduate(CH_A, "등산", "stale", NOW)
    store.clear_graduation(CH_A, "등산")

    assert store.channels_for_topic("등산") == [CH_A]
    assert store.graduated_for_topic("등산") == {}


def test_store_mark_drop_keeps_first_seen_date_for_same_reason(store: Store) -> None:
    """같은 사유가 계속 표시되면 처음 시각을 유지하고, 사유가 바뀌면 새 시각으로 바꾼다."""
    store.mark_drop(CH_A, "등산", "low_fit", "2026-12-01T00:00:00Z")
    store.mark_drop(CH_A, "등산", "low_fit", "2026-12-10T00:00:00Z")
    assert store.drop_marks_for_topic("등산") == {CH_A: ("low_fit", "2026-12-01T00:00:00Z")}

    store.mark_drop(CH_A, "등산", "other_topic", "2026-12-12T00:00:00Z")
    assert store.drop_marks_for_topic("등산") == {CH_A: ("other_topic", "2026-12-12T00:00:00Z")}

    store.clear_drop(CH_A, "등산")
    assert store.drop_marks_for_topic("등산") == {}
