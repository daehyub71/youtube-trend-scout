"""일일 스냅샷의 추적 졸업 배선 테스트 (T8-3). 가짜 ID 만 쓴다."""

from __future__ import annotations

import pathlib
from typing import Any

from pipeline.models import ChannelMetrics
from pipeline.snapshot import graduate_topic
from pipeline.store import Store
from pipeline.tracking import TrackingConfig

CH_A = "UCfake0A"
CH_B = "UCfake0B"
NOW = "2026-12-18T00:00:00Z"
CFG = TrackingConfig(cap_per_topic=200, stale_days=120, excluded_grace_days=14)


def _seed(store: Store, cid: str, last_upload: str) -> None:
    """가짜 채널 한 건을 주제에 넣고 지표를 저장한다."""
    store.upsert_channel(cid, "가짜 채널", "", "", "test", NOW)
    store.link_topic(cid, "hiking", "q", NOW)
    store.save_metrics(ChannelMetrics(cid, NOW, 1000, 1, last_upload_at=last_upload))


def test_tracking_graduate_topic_marks_stale_and_keeps_fresh(tmp_path: pathlib.Path) -> None:
    """업로드가 오래된 채널은 stale 로 졸업하고, 최근 채널은 추적을 이어간다."""
    with Store(tmp_path / "s.sqlite") as store:
        _seed(store, CH_A, "2026-01-01T00:00:00Z")
        _seed(store, CH_B, "2026-12-10T00:00:00Z")
        table: list[dict[str, Any]] = [
            {
                "channel_id": CH_A,
                "dropped": None,
                "last_upload_at": "2026-01-01T00:00:00Z",
                "avg_views_recent": 1000,
            },
            {
                "channel_id": CH_B,
                "dropped": None,
                "last_upload_at": "2026-12-10T00:00:00Z",
                "avg_views_recent": 1000,
            },
        ]
        counts = graduate_topic("hiking", store, table, NOW, CFG, protected=set())
        assert counts == {"stale": 1, "excluded": 0, "over_cap": 0}
        assert store.channels_for_topic("hiking") == [CH_B]
