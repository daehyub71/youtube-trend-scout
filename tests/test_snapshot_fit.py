"""순위표 주제 적합도 테스트 — keywords · min_fit · 빠진 채널 표시. 가짜 자료만 쓴다."""

from __future__ import annotations

import pathlib

from pipeline.models import ChannelMetrics, VideoStats
from pipeline.snapshot import ranking_table
from pipeline.store import Store

ASOF = "2026-12-15T00:00:00Z"
NOW = "2026-12-01T00:00:00Z"
KEYS = ["등산", "백패킹"]
CH_HIT = "UC" + "1" * 22
CH_MISS = "UC" + "2" * 22
CH_CLOSE = "UC" + "3" * 22


def _seed(store: Store, cid: str, titles: list[str], avg: int) -> None:
    """채널 하나에 제목 영상 스냅샷과 지표를 넣는다."""
    store.upsert_channel(cid, f"가짜 {cid[:4]}", "", "", "test", NOW)
    store.link_topic(cid, "hiking", "q", NOW)
    videos = [
        VideoStats(f"{cid[-4:]}v{i}", cid, t, f"2026-12-0{i + 1}T00:00:00Z", 600, 10, None, None, False)
        for i, t in enumerate(titles)
    ]
    store.add_video_snapshots(videos, NOW)
    store.save_metrics(ChannelMetrics(cid, ASOF, avg, 1, total_views_recent=avg))


def test_snapshot_fit_drops_low_fit_channels_to_the_end(tmp_path: pathlib.Path) -> None:
    """min_fit 미만 채널은 rank None · dropped low_fit 으로 목록 끝에 붙는다."""
    with Store(tmp_path / "f.sqlite") as store:
        _seed(store, CH_HIT, ["등산 브이로그", "백패킹 장비", "요리"], 1000)  # 0.67
        _seed(store, CH_MISS, ["요리", "여행", "음식"], 9000)  # 0.0, 평균은 가장 높다
        rows = ranking_table("hiking", store, keywords=KEYS, min_fit=0.4)
    assert [r["channel_id"] for r in rows] == [CH_HIT, CH_MISS]
    assert rows[0]["rank"] == 1 and rows[0]["dropped"] is None
    assert rows[0]["fit"] == 0.67
    assert rows[1]["rank"] is None and rows[1]["dropped"] == "low_fit"
    assert rows[1]["fit"] == 0.0


def test_snapshot_fit_ranks_and_close_calls_only_among_kept(tmp_path: pathlib.Path) -> None:
    """순위 번호와 close_call 은 남은 채널끼리만 계산한다."""
    with Store(tmp_path / "f.sqlite") as store:
        _seed(store, CH_HIT, ["등산 A", "등산 B"], 1000)
        _seed(store, CH_CLOSE, ["백패킹 C", "요리"], 995)
        _seed(store, CH_MISS, ["요리"], 990)  # 빠짐 — 가까운 평균이어도 짝이 되지 않는다
        rows = ranking_table("hiking", store, keywords=KEYS, min_fit=0.4)
    kept = [r for r in rows if r["dropped"] is None]
    assert [r["rank"] for r in kept] == [1, 2]
    assert [r["close_call"] for r in kept] == [True, True]
    dropped = rows[-1]
    assert dropped["channel_id"] == CH_MISS and dropped["close_call"] is False


def test_snapshot_fit_without_keywords_keeps_everything(tmp_path: pathlib.Path) -> None:
    """keywords 가 None 이면 적합도 1.0 으로 전부 남긴다."""
    with Store(tmp_path / "f.sqlite") as store:
        _seed(store, CH_MISS, ["요리"], 500)
        rows = ranking_table("hiking", store)
    assert rows[0]["fit"] == 1.0
    assert rows[0]["rank"] == 1
    assert rows[0]["dropped"] is None
