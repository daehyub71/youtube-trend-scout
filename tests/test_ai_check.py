"""pipeline.ai_check 테스트 — AI 생성 의심 채널 점검 (D56).

네트워크와 ffmpeg 를 쓰지 않는다. 썸네일 가져오기(fetcher)와 ffmpeg 실행(runner)은 가짜로 바꾼다.
채널 DB 는 임시 폴더에 만든 SQLite 파일로 읽는다.
"""

from __future__ import annotations

import json
import pathlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest

from pipeline import ai_check
from pipeline.ai_check import (
    channel_flags,
    disclosure_ratio,
    fetch_channel_thumbs,
    load_words,
    open_readonly,
    read_channel_info,
    read_channel_videos,
    recent_long_videos,
    run_check,
    sheet_command,
    uploads_per_day,
)
from pipeline.models import VideoStats
from pipeline.store import Store

NOW = "2026-12-17T00:00:00Z"


@dataclass
class FakeCalls:
    """가짜 실행기가 받은 인자 목록."""

    calls: list[list[str]]


def _video(
    vid: str,
    published: str,
    duration: int = 600,
    title: str = "fake title",
    is_live: bool = False,
) -> VideoStats:
    """테스트용 영상 통계를 만든다."""
    return VideoStats(
        video_id=vid,
        channel_id="UCfake1",
        title=title,
        published_at=published,
        duration_sec=duration,
        views=100,
        likes=1,
        comments=0,
        is_live=is_live,
        was_stream=False,
    )


def test_ai_check_words_production_only_is_subset() -> None:
    """production_only 목록은 전체 목록의 부분집합이다."""
    full = load_words(production_only=False)
    narrow = load_words(production_only=True)
    assert set(narrow) <= set(full)
    assert "TTS" in narrow
    assert "#AI" not in narrow
    assert "#AI" in full


def test_ai_check_recent_long_videos_filters_and_sorts() -> None:
    """180초 이하 · 진행 중 라이브는 빼고, 공개일 최신순으로 n편만 남긴다."""
    rows = [
        _video("UCfake_a", "2026-12-10T00:00:00Z"),
        _video("UCfake_b", "2026-12-12T00:00:00Z", duration=120),  # 쇼츠 성격
        _video("UCfake_c", "2026-12-13T00:00:00Z", is_live=True),
        _video("UCfake_d", "2026-12-14T00:00:00Z", duration=181),
        _video("UCfake_e", "2026-12-01T00:00:00Z"),
    ]
    got = recent_long_videos(rows, n=2)
    assert [v.video_id for v in got] == ["UCfake_d", "UCfake_a"]


def test_ai_check_disclosure_ratio_counts_titles_case_insensitive() -> None:
    """제목 가운데 낱말이 들어간 비율을 돌려준다(대소문자 무시)."""
    words = ["AI 음성", "#AI"]
    texts = ["ai 음성으로 읽은 책", "평범한 제목", "#ai 입니다", "그냥 리뷰"]
    assert disclosure_ratio(texts, words) == pytest.approx(0.5)


def test_ai_check_disclosure_ratio_empty_is_zero() -> None:
    """제목이 없으면 0.0."""
    assert disclosure_ratio([], ["TTS"]) == 0.0


def test_ai_check_uploads_per_day_counts_last_30_days() -> None:
    """저장된 긴 영상이 적으면 최근 30일 편수 ÷ 30 을 쓴다."""
    published = [f"2026-12-{d:02d}T10:00:00Z" for d in (1, 5, 10)]
    assert uploads_per_day(published, NOW) == pytest.approx(3 / 30)


def test_ai_check_uploads_per_day_span_estimate_wins_when_dense() -> None:
    """15편이 7.5일 안에 몰려 있으면 15 ÷ 기간 값이 더 크므로 그 값을 쓴다."""
    # 15편을 12시간 간격으로 — 가장 새 편 12-16 12:00, 가장 오래된 편 12-09 12:00 → 기간 7일
    newest = datetime(2026, 12, 16, 12, tzinfo=UTC)
    published = [
        (newest - timedelta(hours=12 * i)).strftime("%Y-%m-%dT%H:%M:%SZ") for i in range(15)
    ]
    got = uploads_per_day(published, NOW)
    assert got == pytest.approx(15 / 7.0)
    assert got > 15 / 30


def test_ai_check_uploads_per_day_ignores_wide_span() -> None:
    """15편이 7.5일보다 넓게 퍼지면 span 추정을 쓰지 않는다."""
    published = [f"2026-11-{d:02d}T00:00:00Z" for d in range(1, 16)]
    # 30일 창 밖이라 최근 30일 편수는 0
    assert uploads_per_day(published, NOW) == pytest.approx(0.0)


def test_ai_check_channel_flags_thresholds() -> None:
    """disclosure · description · mass_upload 기준값에서 플래그가 붙는다."""
    assert channel_flags(0.3, False, 0.0) == ["disclosure"]
    assert channel_flags(0.29, True, 2.0) == ["description", "mass_upload"]
    assert channel_flags(0.0, False, 1.9) == []


def test_ai_check_fetch_thumbs_missing_uses_gray(tmp_path: pathlib.Path) -> None:
    """받지 못한 썸네일 자리는 회색 자리표시 파일로 채우고, 8칸을 항상 채운다."""
    gray = tmp_path / "gray.jpg"
    gray.write_bytes(b"gray")
    dest = tmp_path / "UCfake1"

    def fetcher(url: str) -> bytes | None:
        return None if "UCfake_miss" in url else b"jpg"

    paths = fetch_channel_thumbs(["UCfake_ok", "UCfake_miss"], dest, fetcher, gray)
    assert len(paths) == 8
    assert paths[0] == dest / "1.jpg" and paths[0].read_bytes() == b"jpg"
    assert paths[1] == gray
    assert paths[2] == gray  # 영상이 모자란 칸


def test_ai_check_fetch_thumbs_skips_existing(tmp_path: pathlib.Path) -> None:
    """이미 받은 파일이 있으면 다시 받지 않는다(외부 호출 캐시)."""
    gray = tmp_path / "gray.jpg"
    gray.write_bytes(b"gray")
    dest = tmp_path / "UCfake1"
    dest.mkdir()
    (dest / "1.jpg").write_bytes(b"old")
    seen: list[str] = []

    def fetcher(url: str) -> bytes | None:
        seen.append(url)
        return b"new"

    paths = fetch_channel_thumbs(["UCfake_a"], dest, fetcher, gray)
    assert seen == []
    assert paths[0].read_bytes() == b"old"


def test_ai_check_sheet_command_layout(tmp_path: pathlib.Path) -> None:
    """한 줄은 썸네일 8장 + 흰 번호칸, 폭 2000px 이하, 행마다 번호 표시."""
    gray = tmp_path / "gray.jpg"
    rows = [(i, [gray] * 8) for i in range(1, 4)]
    args = sheet_command(tmp_path / "sheet_01.jpg", rows)
    assert args[0] == "ffmpeg"
    assert args.count("-i") == 24
    graph = args[args.index("-filter_complex") + 1]
    assert "hstack=inputs=8" in graph
    assert "vstack=inputs=3" in graph
    assert "drawtext" not in graph  # 이 맥의 ffmpeg 에는 drawtext 가 없다
    assert "pad=iw:ih+10:0:0:white" in graph
    assert args[-1] == str(tmp_path / "sheet_01.jpg")
    assert args[args.index("-q:v") + 1] == "4"
    assert 8 * 240 <= 2000


def test_ai_check_sheet_command_shell_free(tmp_path: pathlib.Path) -> None:
    """ffmpeg 인자는 리스트이고 셸을 거치지 않는다."""
    args = sheet_command(tmp_path / "s.jpg", [(1, [tmp_path / "g.jpg"] * 8)])
    assert all(isinstance(a, str) for a in args)
    assert "vstack" not in args[args.index("-filter_complex") + 1]


def _make_db(path: pathlib.Path) -> None:
    """가짜 채널 · 영상 스냅샷을 넣은 임시 DB 를 만든다."""
    store = Store(path)
    store.upsert_channel("UCfake1", "가짜 채널", "@fake", "AI 음성으로 만든 채널입니다", "api", NOW)
    videos = [
        _video("UCfake_v1", "2026-12-10T00:00:00Z", title="AI 음성 리뷰"),
        _video("UCfake_v2", "2026-12-11T00:00:00Z", title="평범한 리뷰"),
        _video("UCfake_v3", "2026-12-12T00:00:00Z", duration=100),
    ]
    store.add_video_snapshots(videos, NOW)
    store.close()


def test_ai_check_read_only_queries(tmp_path: pathlib.Path) -> None:
    """읽기 전용 연결로 최신 영상 · 채널 정보를 읽는다."""
    db = tmp_path / "db.sqlite"
    _make_db(db)
    conn = open_readonly(db)
    try:
        info = read_channel_info(conn, "UCfake1")
        assert info is not None
        assert info[0] == "가짜 채널"
        assert "AI 음성" in info[1]
        vids = read_channel_videos(conn, "UCfake1")
        assert len(vids) == 3
        assert read_channel_info(conn, "UCnone") is None
    finally:
        conn.close()


def test_ai_check_run_check_writes_index_and_summary(tmp_path: pathlib.Path) -> None:
    """신호만 낼 때(썸네일 끔)도 index.json · summary.md 가 만들어지고 ffmpeg 는 안 부른다."""
    db = tmp_path / "db.sqlite"
    _make_db(db)
    out_root = tmp_path / "out"
    calls = FakeCalls(calls=[])

    def runner(args: list[str]) -> None:
        calls.calls.append(args)

    def fetcher(url: str) -> bytes | None:
        raise AssertionError("썸네일을 받으면 안 된다")

    run_dir = run_check(
        run_key="fake-run",
        channel_ids=["UCfake1"],
        titles={},
        words=load_words(production_only=False),
        now_iso=NOW,
        db_path=db,
        out_root=out_root,
        thumbs=False,
        fetcher=fetcher,
        runner=runner,
    )
    assert run_dir == out_root / "ai_check" / "fake-run"
    assert calls.calls == []
    data = json.loads((run_dir / "index.json").read_text(encoding="utf-8"))
    assert data[0]["channel_id"] == "UCfake1"
    assert data[0]["sheet"] is None
    assert data[0]["video_count"] == 2
    assert data[0]["description_disclosed"] is True
    assert data[0]["disclosure_ratio"] == pytest.approx(0.5)
    assert "disclosure" in data[0]["flags"]
    assert "description" in data[0]["flags"]
    assert len(data[0]["titles"]) == 2
    summary = (run_dir / "summary.md").read_text(encoding="utf-8")
    assert "가짜 채널" in summary


def test_ai_check_run_check_with_thumbs_renders_sheets(tmp_path: pathlib.Path) -> None:
    """썸네일을 켜면 가짜 가져오기 · 가짜 실행기로 시트 이름이 index 에 붙는다."""
    db = tmp_path / "db.sqlite"
    _make_db(db)
    out_root = tmp_path / "out"
    calls = FakeCalls(calls=[])

    def runner(args: list[str]) -> None:
        calls.calls.append(args)

    def fetcher(url: str) -> bytes | None:
        return b"jpg"

    run_dir = run_check(
        run_key="fake-run",
        channel_ids=["UCfake1"],
        titles={},
        words=load_words(production_only=False),
        now_iso=NOW,
        db_path=db,
        out_root=out_root,
        thumbs=True,
        fetcher=fetcher,
        runner=runner,
    )
    data = json.loads((run_dir / "index.json").read_text(encoding="utf-8"))
    assert data[0]["sheet"] == "sheet_01.jpg"
    assert data[0]["row"] == 1
    assert any(a[-1].endswith("sheet_01.jpg") for a in calls.calls)
    assert (run_dir / "thumbs" / "UCfake1" / "1.jpg").exists()


def test_ai_check_sheet_splits_six_rows_per_sheet(tmp_path: pathlib.Path) -> None:
    """채널 7곳이면 시트 2장, 7번째 줄은 sheet_02."""
    assert ai_check.ROWS_PER_SHEET == 6
    assert ai_check.sheet_name(6) == "sheet_01.jpg"
    assert ai_check.sheet_name(7) == "sheet_02.jpg"
