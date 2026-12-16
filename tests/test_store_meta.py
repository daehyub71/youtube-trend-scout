"""저장소 meta 표 · channel_info 테스트 (T1-8 보조). 가짜 자료만 쓴다."""

from __future__ import annotations

import pathlib

from pipeline.models import ChannelStats
from pipeline.store import Store

CH_A = "UCfakeAAAAAAAAAAAAAAAAAA"


def test_store_meta_set_get_and_overwrite(tmp_path: pathlib.Path) -> None:
    """meta 는 없으면 None, 넣은 뒤 읽히고, 다시 넣으면 덮어쓴다."""
    with Store(tmp_path / "m.sqlite") as store:
        assert store.get_meta("units:2026-12-15") is None
        store.set_meta("units:2026-12-15", "120")
        assert store.get_meta("units:2026-12-15") == "120"
        store.set_meta("units:2026-12-15", "250")
        assert store.get_meta("units:2026-12-15") == "250"


def test_store_channel_info_returns_title_handle_description_and_latest_subs(tmp_path: pathlib.Path) -> None:
    """channel_info 는 채널 표의 값과 가장 최근 스냅샷의 구독자를 돌려준다. 없으면 None."""
    with Store(tmp_path / "m.sqlite") as store:
        assert store.channel_info(CH_A) is None
        store.upsert_channel(CH_A, "가짜 채널", "@fake", "소개", "test", "2026-12-01T00:00:00Z")
        store.add_channel_snapshot(
            ChannelStats(CH_A, "가짜 채널", "", 100, 1, 1, "2020-01-01T00:00:00Z", ""),
            "2026-12-01T00:00:00Z",
        )
        store.add_channel_snapshot(
            ChannelStats(CH_A, "가짜 채널", "", 250, 1, 1, "2020-01-01T00:00:00Z", ""),
            "2026-12-05T00:00:00Z",
        )
        info = store.channel_info(CH_A)
        assert info == {
            "channel_id": CH_A,
            "title": "가짜 채널",
            "handle": "@fake",
            "description": "소개",
            "subscribers": 250,
        }
