"""Store.recent_video_titles 테스트 — 최근 스냅샷의 제목 목록. 가짜 자료만 쓴다."""

from __future__ import annotations

import pathlib

from pipeline.models import VideoStats
from pipeline.store import Store

CH = "UCfakeTTTTTTTTTTTTTTTTTTT"


def _v(i: int, title: str, published: str) -> VideoStats:
    return VideoStats(f"t{i}", CH, title, published, 600, 10, None, None, False)


def test_store_recent_titles_uses_latest_snapshot_newest_first(tmp_path: pathlib.Path) -> None:
    """가장 최근 taken_at 의 제목을 공개일 최신순으로 준다."""
    with Store(tmp_path / "t.sqlite") as store:
        store.add_video_snapshots([_v(1, "옛 제목", "2026-11-01T00:00:00Z")], "2026-12-01T00:00:00Z")
        store.add_video_snapshots(
            [_v(2, "첫 제목", "2026-12-01T00:00:00Z"), _v(3, "둘째 제목", "2026-12-05T00:00:00Z")],
            "2026-12-10T00:00:00Z",
        )
        assert store.recent_video_titles(CH) == ["둘째 제목", "첫 제목"]


def test_store_recent_titles_with_explicit_taken_at_and_empty(tmp_path: pathlib.Path) -> None:
    """taken_at 을 주면 그 시각 스냅샷을, 기록이 없으면 빈 목록을 준다."""
    with Store(tmp_path / "t.sqlite") as store:
        assert store.recent_video_titles(CH) == []
        store.add_video_snapshots([_v(1, "옛 제목", "2026-11-01T00:00:00Z")], "2026-12-01T00:00:00Z")
        store.add_video_snapshots([_v(2, "새 제목", "2026-12-01T00:00:00Z")], "2026-12-10T00:00:00Z")
        assert store.recent_video_titles(CH, "2026-12-01T00:00:00Z") == ["옛 제목"]
