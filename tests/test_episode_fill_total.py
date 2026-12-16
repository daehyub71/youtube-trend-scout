"""fill-total: 편 자료의 총 조회수 칸을 저장소 스냅샷으로 채우는 기능 테스트. 가짜 자료만 쓴다."""

from __future__ import annotations

import dataclasses
import json
import pathlib

import pytest

from pipeline import episode as episode_mod
from pipeline.episode import CRITERIA_METRIC, fill_total_episode
from pipeline.models import VideoStats
from pipeline.schema import Episode
from pipeline.schema_io import episode_from_dict, validate_episode
from pipeline.store import Store

EXAMPLE = pathlib.Path(__file__).resolve().parents[1] / "config" / "examples" / "episode.example.json"
ASOF = "2026-12-15T00:00:00Z"


def _example() -> Episode:
    """예시 편 자료(가짜 값)를 읽는다."""
    return episode_from_dict(json.loads(EXAMPLE.read_text(encoding="utf-8")))


def _snap(vid: str, views: int, taken_at: str = ASOF) -> VideoStats:
    """가짜 영상 스냅샷 한 건."""
    return VideoStats(
        video_id=vid,
        channel_id="UCEXAMPLE000000000000001",
        title=f"가짜 영상 {vid}",
        published_at="2026-12-01T00:00:00Z",
        duration_sec=600,
        views=views,
        likes=None,
        comments=None,
        is_live=False,
    )


def test_fill_total_sums_latest_snapshot_at_or_before_asof(tmp_path: pathlib.Path) -> None:
    """영상마다 asof 이하 가장 최근 스냅샷 조회수를 정확히 합한다. 이후 스냅샷은 쓰지 않는다."""
    ep = _example()
    with Store(tmp_path / "s.sqlite") as store:
        store.add_video_snapshots([_snap("FAKEVID0001", 100, "2026-12-10T00:00:00Z")], "2026-12-10T00:00:00Z")
        store.add_video_snapshots([_snap("FAKEVID0001", 150)], ASOF)
        store.add_video_snapshots([_snap("FAKEVID0002", 200)], ASOF)
        store.add_video_snapshots([_snap("FAKEVID0003", 300)], ASOF)
        store.add_video_snapshots([_snap("FAKEVID0003", 999, "2026-12-20T00:00:00Z")], "2026-12-20T00:00:00Z")
        new, warnings = fill_total_episode(store, ep)
    first = next(c for c in new.channels + new.reserve if c.channel_id == ep.channels[0].channel_id)
    assert first.total_views_recent == 150 + 200 + 300  # 0001 은 최신(12-15), 0003 의 12-20 값은 제외
    assert not any(ep.channels[0].title in w and "기록 없는" in w for w in warnings)
    assert new.criteria["metric"] == CRITERIA_METRIC
    assert validate_episode(new) == []


def test_fill_total_falls_back_to_avg_times_n_used_when_missing(tmp_path: pathlib.Path) -> None:
    """기록이 하나도 없는 채널은 평균 × 편수로 채우고 경고한다."""
    ep = _example()
    with Store(tmp_path / "s.sqlite") as store:
        new, warnings = fill_total_episode(store, ep)
    for old, fixed in zip(ep.channels, new.channels, strict=True):
        assert fixed.total_views_recent == old.avg_views_recent * old.n_used
    assert warnings  # 빈 저장소이므로 기록 없는 영상 경고가 있다
    assert validate_episode(new) == []


def test_fill_total_reranks_when_total_order_changes(tmp_path: pathlib.Path) -> None:
    """총 조회수 순서가 바뀌면 순위 번호와 가까운 순위를 다시 매긴다."""
    ep = _example()
    # 2위 채널에 기록을 크게 넣어 총 조회수 1위로 만든다
    second = ep.channels[1]
    with Store(tmp_path / "s.sqlite") as store:
        for vid in second.recent_video_ids:
            store.add_video_snapshots([_snap(vid, 10**6)], ASOF)
        new, warnings = fill_total_episode(store, ep)
    assert new.channels[0].channel_id == second.channel_id
    assert [c.rank for c in new.channels] == list(range(1, len(new.channels) + 1))
    assert any("순서가 바뀌어" in w for w in warnings)
    assert validate_episode(new) == []


def test_fill_total_cli_rewrites_cached_episode(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """fill-total 명령은 캐시 episode.json 을 임시 폴더에서 읽고 같은 자리에 다시 쓴다."""
    monkeypatch.setattr(episode_mod, "cache_dir", lambda: tmp_path / "cache")
    monkeypatch.setattr("pipeline.store.cache_dir", lambda: tmp_path / "cache")
    out = tmp_path / "cache" / "episodes" / "fake-key"
    out.mkdir(parents=True)
    ep = dataclasses.replace(_example(), key="fake-key")
    from pipeline.schema_io import episode_to_dict

    (out / "episode.json").write_text(json.dumps(episode_to_dict(ep), ensure_ascii=False), encoding="utf-8")
    assert episode_mod.main(["fill-total", "--episode", "fake-key"]) == 0
    saved = episode_from_dict(json.loads((out / "episode.json").read_text(encoding="utf-8")))
    assert saved.criteria["metric"] == CRITERIA_METRIC
    assert all(c.total_views_recent > 0 for c in saved.channels)
