"""Store.upsert_channel 핸들 갱신 테스트 (L). 가짜 자료만 쓴다."""

from __future__ import annotations

import pathlib

from pipeline.store import Store

CH = "UCfakeHHHHHHHHHHHHHHHHHH"


def test_store_handle_filled_later_and_kept_when_empty(tmp_path: pathlib.Path) -> None:
    """기존 채널도 핸들이 비어 있지 않으면 갱신하고, 빈 값이면 기존 핸들을 유지한다."""
    with Store(tmp_path / "hd.sqlite") as store:
        store.upsert_channel(CH, "가짜", "", "소개", "test", "2026-12-01T00:00:00Z")
        assert (store.channel_info(CH) or {})["handle"] == ""
        store.upsert_channel(CH, "가짜", "@fake", "소개", "test", "2026-12-02T00:00:00Z")
        assert (store.channel_info(CH) or {})["handle"] == "@fake"
        store.upsert_channel(CH, "가짜", "", "소개", "test", "2026-12-03T00:00:00Z")
        assert (store.channel_info(CH) or {})["handle"] == "@fake"
