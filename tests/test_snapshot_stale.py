"""순위표 지난 값 제외 테스트 (D). 가장 최근 날짜와 다른 날짜의 지표는 뺀다. 가짜 자료만 쓴다."""

from __future__ import annotations

import pathlib

from pipeline.models import ChannelMetrics
from pipeline.snapshot import ranking_table
from pipeline.store import Store

CH_A = "UC" + "p" * 22
CH_B = "UC" + "q" * 22
CH_C = "UC" + "r" * 22
NOW = "2026-12-01T00:00:00Z"


def _seed(store: Store, cid: str, asof: str, avg: int) -> None:
    store.upsert_channel(cid, f"가짜 {cid[-2:]}", "", "", "test", NOW)
    store.link_topic(cid, "hiking", "q", NOW)
    store.save_metrics(ChannelMetrics(cid, asof, avg, 1))


def test_stale_drops_channels_from_an_older_day(tmp_path: pathlib.Path) -> None:
    """최근 날짜 지표가 있는 채널만 순위에 남기고, 지난 날짜 채널은 끝에 stale 로 붙인다."""
    with Store(tmp_path / "s.sqlite") as store:
        _seed(store, CH_A, "2026-12-15T00:00:00Z", 1000)
        _seed(store, CH_B, "2026-12-13T00:00:00Z", 9000)
        rows = ranking_table("hiking", store)
    assert [r["channel_id"] for r in rows] == [CH_A, CH_B]
    assert rows[0]["rank"] == 1 and rows[0]["dropped"] is None
    assert rows[1]["rank"] is None and rows[1]["dropped"] == "stale"


def test_stale_same_day_different_time_is_fresh(tmp_path: pathlib.Path) -> None:
    """날짜(앞 10자)가 같으면 시각이 달라도 최신이다."""
    with Store(tmp_path / "s.sqlite") as store:
        _seed(store, CH_A, "2026-12-15T06:00:00Z", 1000)
        _seed(store, CH_C, "2026-12-15T00:00:00Z", 900)
        rows = ranking_table("hiking", store)
    assert all(r["dropped"] is None for r in rows)
