"""스냅샷 정리 테스트 (B · L · M) — 묶음 실패 · 빠진 채널 · 항상 30일 삭제 · 제목 갱신 · 파일 정리. 가짜 자료만 쓴다."""

from __future__ import annotations

import datetime as dt
import os
import pathlib
import sqlite3
import time
import urllib.parse
from typing import Any

import pytest

from pipeline.api.quota import QuotaBudget
from pipeline.api.youtube import YouTubeApiError, YouTubeClient
from pipeline.models import ChannelStats
from pipeline.snapshot import purge_old_files, run
from pipeline.store import Store

FAKE_KEY = "FAKE-KEY-HOUSEKEEPING-SHOULD-NOT-LEAK"
NOW = "2026-12-01T00:00:00Z"
CH_A = "UC" + "m" * 22
CH_B = "UC" + "n" * 22
CH_C = "UC" + "o" * 22


def _client(handler: Any) -> YouTubeClient:
    def fetch(url: str) -> dict[str, Any]:
        parsed = urllib.parse.urlparse(url)
        return handler(parsed.path.rsplit("/", 1)[-1], urllib.parse.parse_qs(parsed.query))

    return YouTubeClient(FAKE_KEY, QuotaBudget(), fetch=fetch)


def _chan_item(cid: str, title: str = "가짜 채널") -> dict[str, Any]:
    return {
        "id": cid,
        "snippet": {"title": title, "description": "문의 a@b.com", "publishedAt": "2020-01-01T00:00:00Z",
                    "country": "KR"},
        "statistics": {"subscriberCount": "2000", "viewCount": "1", "videoCount": "1"},
    }


def _empty_playlists(endpoint: str, params: dict[str, list[str]], channels: Any) -> dict[str, Any]:
    if endpoint == "channels":
        return channels(params)
    return {"items": []}


def test_housekeeping_failed_chunk_is_counted_and_run_continues(tmp_path: pathlib.Path) -> None:
    """50개 묶음 하나가 실패하면 그 묶음 채널을 failed 로 세고 다음 묶음을 계속 받는다."""
    ids = [f"UC{i:022d}" for i in range(60)]
    with Store(tmp_path / "h.sqlite") as store:
        for cid in ids:
            store.link_topic(cid, "hiking", "q", NOW)

        def channels(params: dict[str, list[str]]) -> dict[str, Any]:
            req = params["id"][0].split(",")
            if req[0] == ids[0]:
                raise YouTubeApiError("서버 오류", status=500)
            return {"items": [_chan_item(c) for c in req]}

        summary = run("hiking", store, _client(lambda e, p: _empty_playlists(e, p, channels)), NOW)
    assert summary["failed"] == 50
    assert summary["channels"] == 10


def test_housekeeping_counts_channels_missing_from_response(tmp_path: pathlib.Path) -> None:
    """응답에 없는 채널(삭제 · 정지)은 failed 로 센다."""
    with Store(tmp_path / "h.sqlite") as store:
        for cid in (CH_A, CH_B, CH_C):
            store.link_topic(cid, "hiking", "q", NOW)

        def channels(params: dict[str, list[str]]) -> dict[str, Any]:
            return {"items": [_chan_item(c) for c in params["id"][0].split(",") if c != CH_C]}

        summary = run("hiking", store, _client(lambda e, p: _empty_playlists(e, p, channels)), NOW)
    assert summary["failed"] == 1
    assert summary["channels"] == 2


def test_housekeeping_purges_30_days_even_when_run_raises(tmp_path: pathlib.Path) -> None:
    """예상 밖 오류로 중단돼도 끝의 30일 삭제는 실행된다."""
    path = tmp_path / "h.sqlite"
    with Store(path) as store:
        store.link_topic(CH_A, "hiking", "q", NOW)
        store.add_channel_snapshot(
            ChannelStats(CH_B, "가짜", "", 1, 1, 1, "2020-01-01T00:00:00Z", ""), "2026-10-01T00:00:00Z"
        )

        def handler(endpoint: str, params: dict[str, list[str]]) -> dict[str, Any]:
            if endpoint == "channels":
                return {"items": [_chan_item(CH_A)]}
            raise RuntimeError("예상 밖 오류")

        with pytest.raises(RuntimeError):
            run("hiking", store, _client(handler), NOW)
    con = sqlite3.connect(str(path))
    left = con.execute("SELECT COUNT(*) FROM channel_snapshots WHERE taken_at < '2026-11-01T00:00:00Z'").fetchone()
    con.close()
    assert left == (0,)


def test_housekeeping_refreshes_title_and_strips_contacts(tmp_path: pathlib.Path) -> None:
    """실행 때마다 제목 · 소개(연락처 지움)를 channels 에 갱신한다."""
    with Store(tmp_path / "h.sqlite") as store:
        store.upsert_channel(CH_A, "옛 제목", "", "옛 소개", "test", NOW)
        store.link_topic(CH_A, "hiking", "q", NOW)

        def channels(params: dict[str, list[str]]) -> dict[str, Any]:
            return {"items": [_chan_item(CH_A, "새 제목")]}

        run("hiking", store, _client(lambda e, p: _empty_playlists(e, p, channels)), NOW)
        info = store.channel_info(CH_A)
    assert info is not None
    assert info["title"] == "새 제목"
    assert "a@b.com" not in info["description"]


def test_housekeeping_purge_old_files_removes_only_old_files(tmp_path: pathlib.Path) -> None:
    """cutoff 보다 오래된 수정 시각의 파일만 지우고 개수를 돌려준다."""
    root = tmp_path / "raw"
    (root / "d").mkdir(parents=True)
    old = root / "d" / "old.json"
    new = root / "new.json"
    old.write_text("x", encoding="utf-8")
    new.write_text("y", encoding="utf-8")
    now_epoch = time.time()
    os.utime(old, (now_epoch - 40 * 86400, now_epoch - 40 * 86400))
    assert purge_old_files(root, now_epoch - 30 * 86400) == 1
    assert not old.exists()
    assert new.exists()


def test_housekeeping_purge_old_files_missing_root(tmp_path: pathlib.Path) -> None:
    """없는 폴더는 0개."""
    assert purge_old_files(tmp_path / "none", 0.0) == 0


def test_housekeeping_run_purges_old_files_in_given_roots(tmp_path: pathlib.Path) -> None:
    """run 의 file_roots 로 준 폴더에서 30일 넘은 파일을 지우고 summary 에 센다."""
    root = tmp_path / "raw"
    root.mkdir()
    old = root / "old.json"
    old.write_text("x", encoding="utf-8")
    old_epoch = dt.datetime(2026, 10, 1, tzinfo=dt.UTC).timestamp()
    os.utime(old, (old_epoch, old_epoch))
    with Store(tmp_path / "h.sqlite") as store:
        summary = run("hiking", store, _client(lambda e, p: {"items": []}), NOW, file_roots=[root])
    assert summary["files"] == 1
    assert not old.exists()
