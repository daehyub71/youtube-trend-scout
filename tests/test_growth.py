"""성장 지수 테스트 (SPEC F7). 실제 API·실제 채널명은 쓰지 않는다 — 가짜 ID·가짜 제목만 쓴다."""

from __future__ import annotations

import json
import pathlib

import pytest

from pipeline.growth import (
    GrowthConfig,
    channel_growth,
    load_config,
    topic_growth,
)
from pipeline.models import ChannelStats, VideoStats
from pipeline.store import Store

CH_A = "UCfake0001" + "a" * 14
CH_B = "UCfake0002" + "b" * 14
CH_C = "UCfake0003" + "c" * 14
T0 = "2026-12-15T00:00:00Z"
T1 = "2026-12-16T00:00:00Z"  # 24시간 뒤
NOW = "2026-12-17T00:00:00Z"
CFG = GrowthConfig(alpha_now=0.25, alpha_new=1.0, shorts_beta=0.5, min_hours=6)


def _chan(channel_id: str, subs: int | None, view_count: int) -> ChannelStats:
    """가짜 채널 통계를 만든다."""
    return ChannelStats(
        channel_id=channel_id,
        title="fake channel",
        description="",
        subscribers=subs,
        view_count=view_count,
        video_count=10,
        published_at="2020-01-01T00:00:00Z",
        country="",
    )


def _video(video_id: str, channel_id: str, views: int, duration: int) -> VideoStats:
    """가짜 영상 통계를 만든다."""
    return VideoStats(
        video_id=video_id,
        channel_id=channel_id,
        title="fake video",
        published_at="2026-12-01T00:00:00Z",
        duration_sec=duration,
        views=views,
        likes=None,
        comments=None,
        is_live=False,
    )


@pytest.fixture
def store(tmp_path: pathlib.Path) -> Store:
    """임시 SQLite 저장소."""
    s = Store(tmp_path / "t.sqlite")
    yield s
    s.close()


def _snap(
    store: Store,
    channel_id: str,
    taken_at: str,
    subs: int | None,
    view_count: int,
    videos: list[VideoStats],
) -> None:
    """채널·영상 스냅샷을 한 번에 넣는다 (같은 taken_at)."""
    store.add_channel_snapshot(_chan(channel_id, subs, view_count), taken_at)
    store.add_video_snapshots(videos, taken_at)


def test_growth_load_config_reads_json(tmp_path: pathlib.Path) -> None:
    """설정 파일을 읽어 값을 채운다."""
    path = tmp_path / "growth.json"
    path.write_text(
        json.dumps({"alpha_now": 0.25, "alpha_new": 1.0, "shorts_beta": 0.5, "min_hours": 6}),
        encoding="utf-8",
    )
    cfg = load_config(path)
    assert cfg == CFG


def test_growth_load_config_rejects_alpha_new_below_one(tmp_path: pathlib.Path) -> None:
    """α_new < 1.0 은 규약 위반 — ValueError."""
    path = tmp_path / "growth.json"
    path.write_text(
        json.dumps({"alpha_now": 0.25, "alpha_new": 0.7, "shorts_beta": 0.5, "min_hours": 6}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        load_config(path)


def test_growth_formula_now_and_new(store: Store) -> None:
    """score = Δ값 / (Δ시간 × max(구독자, 1000)^α). 구독자 4000, Δ값 2400, 24시간."""
    _snap(store, CH_A, T0, 4000, 100, [_video("v1", CH_A, 100, 600)])
    _snap(store, CH_A, T1, 4000, 2500, [_video("v1", CH_A, 2500, 600)])
    res = channel_growth(store, CH_A, T0, NOW, CFG)
    assert res is not None
    assert res.delta_value == 2400
    assert res.delta_hours == pytest.approx(24.0)
    assert res.subscribers == 4000
    assert res.score_now == pytest.approx(2400 / (24 * 4000**0.25))
    assert res.score_new == pytest.approx(2400 / (24 * 4000**1.0))


def test_growth_subscriber_floor(store: Store) -> None:
    """구독자가 1000 아래거나 None 이면 1000 으로 본다."""
    _snap(store, CH_A, T0, None, 0, [_video("v1", CH_A, 0, 600)])
    _snap(store, CH_A, T1, None, 240, [_video("v1", CH_A, 240, 600)])
    res = channel_growth(store, CH_A, T0, NOW, CFG)
    assert res is not None
    assert res.score_new == pytest.approx(240 / (24 * 1000))


def test_growth_shorts_multiplied_by_beta(store: Store) -> None:
    """쇼츠(180초 이하) 증가분만 β=0.5 를 곱한 뒤 더한다."""
    _snap(
        store,
        CH_A,
        T0,
        1000,
        0,
        [_video("long", CH_A, 100, 900), _video("short", CH_A, 100, 60)],
    )
    _snap(
        store,
        CH_A,
        T1,
        1000,
        0,
        [_video("long", CH_A, 300, 900), _video("short", CH_A, 500, 60)],
    )
    res = channel_growth(store, CH_A, T0, NOW, CFG)
    assert res is not None
    # 긴 영상 +200, 쇼츠 +400 × 0.5 = 200 → 합계 400
    assert res.delta_value == pytest.approx(400)


def test_growth_delta_hours_from_actual_timestamps(store: Store) -> None:
    """Δ시간은 예정 간격이 아니라 실제 taken_at 차이로 잰다 (36시간 간격)."""
    t_late = "2026-12-16T12:00:00Z"
    _snap(store, CH_A, T0, 1000, 0, [_video("v1", CH_A, 0, 600)])
    _snap(store, CH_A, t_late, 1000, 360, [_video("v1", CH_A, 360, 600)])
    res = channel_growth(store, CH_A, T0, NOW, CFG)
    assert res is not None
    assert res.delta_hours == pytest.approx(36.0)
    assert res.score_now == pytest.approx(360 / (36 * 1000**0.25))


def test_growth_too_short_window_returns_none(store: Store) -> None:
    """Δ시간이 min_hours(6) 보다 짧으면 None."""
    t_short = "2026-12-15T05:00:00Z"
    _snap(store, CH_A, T0, 1000, 0, [_video("v1", CH_A, 0, 600)])
    _snap(store, CH_A, t_short, 1000, 50, [_video("v1", CH_A, 50, 600)])
    assert channel_growth(store, CH_A, T0, NOW, CFG) is None


def test_growth_single_snapshot_returns_none(store: Store) -> None:
    """스냅샷이 하나뿐이면 증가를 잴 수 없어 None."""
    _snap(store, CH_A, T0, 1000, 0, [_video("v1", CH_A, 0, 600)])
    assert channel_growth(store, CH_A, T0, NOW, CFG) is None


def test_growth_fallback_to_channel_view_count(store: Store) -> None:
    """영상이 두 시점에 겹치지 않으면 채널 총 조회수 증가로 대신한다 (β 없음)."""
    _snap(store, CH_A, T0, 1000, 1000, [_video("old", CH_A, 900, 600)])
    _snap(store, CH_A, T1, 1000, 1500, [_video("new", CH_A, 50, 60)])
    res = channel_growth(store, CH_A, T0, NOW, CFG)
    assert res is not None
    assert res.delta_value == 500


def test_growth_topic_sorted_by_score_now(store: Store) -> None:
    """주제 채널을 score_now 내림차순으로 돌려주고, 짧은 창 채널은 뺀다."""
    store.link_topic(CH_A, "hiking", "q", T0)
    store.link_topic(CH_B, "hiking", "q", T0)
    store.link_topic(CH_C, "hiking", "q", T0)
    _snap(store, CH_A, T0, 1000, 0, [_video("a", CH_A, 0, 600)])
    _snap(store, CH_A, T1, 1000, 100, [_video("a", CH_A, 100, 600)])
    _snap(store, CH_B, T0, 1000, 0, [_video("b", CH_B, 0, 600)])
    _snap(store, CH_B, T1, 1000, 500, [_video("b", CH_B, 500, 600)])
    _snap(store, CH_C, T0, 1000, 0, [_video("c", CH_C, 0, 600)])
    _snap(store, CH_C, "2026-12-15T01:00:00Z", 1000, 9, [_video("c", CH_C, 9, 600)])
    results = topic_growth(store, "hiking", 7, CFG, NOW)
    assert [r.channel_id for r in results] == [CH_B, CH_A]
    assert results[0].score_now >= results[1].score_now
