"""cutoff 적용 범위 테스트 (0번 수정) — 순위 숫자와 같은 시점의 영상만 본다. 가짜 자료만 쓴다."""

from __future__ import annotations

from pipeline.metrics import compute_metrics
from pipeline.models import ChannelStats, VideoStats

FAKE_CH = "UC" + "c" * 22
ASOF = "2026-12-15T00:00:00Z"
CUTOFF = "2026-12-03T00:00:00Z"


def _vid(i: int, day: int, views: int) -> VideoStats:
    return VideoStats(
        video_id=f"c{i}",
        channel_id=FAKE_CH,
        title="가짜 영상",
        published_at=f"2026-12-{day:02d}T00:00:00Z",
        duration_sec=900,
        views=views,
        likes=None,
        comments=None,
        is_live=False,
    )


def _chan() -> ChannelStats:
    return ChannelStats(FAKE_CH, "가짜 채널", "", 1000, 0, 0, "2020-01-01T00:00:00Z", "")


def test_metrics_cutoff_also_limits_top_last_upload_and_long_count() -> None:
    """cutoff 이후 게시 영상은 최고 조회수 · 최근 업로드 · 일반 영상 수 계산에서도 뺀다."""
    videos = [_vid(1, 1, 100), _vid(2, 2, 9000), _vid(3, 5, 99999)]
    m = compute_metrics(_chan(), videos, None, ASOF, cutoff=CUTOFF)
    assert m.top_video_id == "c2"
    assert m.top_video_views == 9000
    assert m.last_upload_at == "2026-12-02T00:00:00Z"
    assert m.long_count == 2


def test_metrics_without_cutoff_keeps_all_regular_videos() -> None:
    """cutoff 가 없으면 전체 일반 영상을 쓴다."""
    videos = [_vid(1, 1, 100), _vid(2, 2, 9000), _vid(3, 5, 99999)]
    m = compute_metrics(_chan(), videos, None, ASOF)
    assert m.top_video_id == "c3"
    assert m.last_upload_at == "2026-12-05T00:00:00Z"
    assert m.long_count == 3
