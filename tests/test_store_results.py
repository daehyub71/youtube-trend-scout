"""Store 의 편 성과 표(F33) 테스트 — 기록 · 30일 삭제 · 최신 1줄 보존."""

from __future__ import annotations

import pathlib

import pytest

from pipeline.store import Store


def _count(store: Store, episode: str) -> int:
    """테스트 전용: 편의 성과 줄 수를 센다(저장소 공개 API 에는 넣지 않는다)."""
    row = store._conn.execute(
        "SELECT COUNT(*) FROM episode_results WHERE episode_key = ?", (episode,)
    ).fetchone()
    return int(row[0])


@pytest.fixture
def store(tmp_path: pathlib.Path) -> Store:
    """tmp 경로에 새 저장소를 열어 준다."""
    s = Store(tmp_path / "results.sqlite")
    yield s
    s.close()


def test_store_results_latest_returns_newest_per_episode(store: Store) -> None:
    """같은 편에 여러 번 기록하면 가장 최근 줄의 조회수 · 시각 · 영상 id 를 돌려준다."""
    store.record_episode_result("hiking-longform", "VID_OLD", 1000, "2026-12-01T00:00:00Z")
    store.record_episode_result("hiking-longform", "VID_NEW", 2500, "2026-12-10T00:00:00Z")
    store.record_episode_result("other-ep", "VID_X", 7, "2026-12-05T00:00:00Z")
    latest = store.latest_episode_results()
    assert latest["hiking-longform"] == (2500, "2026-12-10T00:00:00Z", "VID_NEW")
    assert latest["other-ep"] == (7, "2026-12-05T00:00:00Z", "VID_X")


def test_store_results_purge_drops_old_rows_but_keeps_latest(store: Store) -> None:
    """30일보다 오래된 줄은 지우고, 같은 편의 최신 1줄은 나이와 상관없이 남긴다."""
    store.record_episode_result("ep", "V1", 10, "2026-09-01T00:00:00Z")
    store.record_episode_result("ep", "V2", 20, "2026-09-15T00:00:00Z")
    store.record_episode_result("ep", "V3", 30, "2026-12-16T00:00:00Z")
    assert store.latest_episode_results()["ep"][0] == 30
    count = _count(store, "ep")
    assert count == 1


def test_store_results_keeps_recent_rows_inside_30_days(store: Store) -> None:
    """30일 안의 줄은 지우지 않는다."""
    store.record_episode_result("ep", "V1", 10, "2026-12-01T00:00:00Z")
    store.record_episode_result("ep", "V2", 20, "2026-12-16T00:00:00Z")
    assert _count(store, "ep") == 2
