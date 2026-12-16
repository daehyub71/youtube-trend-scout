"""순수 지표 함수 테스트 (T1-4 · T1-5). 가짜 자료만 쓴다."""

from __future__ import annotations

from pipeline.metrics import (
    SHORT_MAX_SEC,
    close_calls,
    compute_metrics,
    rank,
    select_regular,
)
from pipeline.models import ChannelMetrics, ChannelStats, VideoStats

FAKE_CH = "UC" + "b" * 22
ASOF = "2026-12-15T00:00:00Z"


def vid(
    i: int,
    *,
    day: int = 1,
    dur: int = 600,
    views: int = 1000,
    live: bool = False,
) -> VideoStats:
    """가짜 영상 한 건. day 는 2026-12-DD 공개일."""
    return VideoStats(
        video_id=f"v{i}",
        channel_id=FAKE_CH,
        title=f"가짜 영상 {i}",
        published_at=f"2026-12-{day:02d}T00:00:00Z",
        duration_sec=dur,
        views=views,
        likes=None,
        comments=None,
        is_live=live,
    )


def chan(subs: int | None = 1000) -> ChannelStats:
    """가짜 채널 한 건."""
    return ChannelStats(
        channel_id=FAKE_CH,
        title="가짜 채널",
        description="",
        subscribers=subs,
        view_count=0,
        video_count=0,
        published_at="2020-01-01T00:00:00Z",
        country="",
    )


def cm(cid: str, avg: int | None) -> ChannelMetrics:
    """가짜 채널 지표(순위 테스트용)."""
    return ChannelMetrics(
        channel_id=cid, asof=ASOF, avg_views_recent=avg, n_used=0 if avg is None else 1, total_views_recent=avg
    )


def test_metrics_short_max_is_180() -> None:
    """쇼츠 판정 기준은 180초다."""
    assert SHORT_MAX_SEC == 180


def test_metrics_select_regular_by_duration_boundary() -> None:
    """길이 기준: 180초 이하는 쇼츠, 181초부터 일반 영상."""
    videos = [vid(1, dur=60), vid(2, dur=180), vid(3, dur=181)]
    assert [v.video_id for v in select_regular(videos, None)] == ["v3"]


def test_metrics_select_regular_by_long_ids_overrides_duration() -> None:
    """긴 영상 재생목록 방식: 길이와 상관없이 long_ids 에 든 것만 일반 영상."""
    videos = [vid(1, dur=60), vid(2, dur=900)]
    assert [v.video_id for v in select_regular(videos, ["v1"])] == ["v1"]


def test_metrics_select_regular_excludes_live_in_both_modes() -> None:
    """라이브 · 라이브 다시보기는 두 방식 모두에서 일반 영상이 아니다."""
    videos = [vid(1, dur=900, live=True), vid(2, dur=900)]
    assert [v.video_id for v in select_regular(videos, None)] == ["v2"]
    assert [v.video_id for v in select_regular(videos, ["v1", "v2"])] == ["v2"]


def test_metrics_select_regular_sorted_newest_first() -> None:
    """일반 영상은 공개일 내림차순이다."""
    videos = [vid(1, day=1, dur=900), vid(2, day=9, dur=900), vid(3, day=5, dur=900)]
    assert [v.video_id for v in select_regular(videos, None)] == ["v2", "v3", "v1"]


def test_metrics_average_uses_only_latest_10() -> None:
    """일반 영상 12편이면 최근 10편 평균만 쓴다. 조회수는 day 가 클수록 크다."""
    videos = [vid(i, day=i, dur=900, views=100 * i) for i in range(1, 13)]
    m = compute_metrics(chan(), videos, None, ASOF)
    # 최근 10편: day 3..12 → views 300..1200, 평균 750
    assert m.avg_views_recent == 750
    assert m.n_used == 10
    assert len(m.video_ids) == 10
    assert "v1" not in m.video_ids and "v2" not in m.video_ids


def test_metrics_average_rounds_to_int() -> None:
    """평균은 정수로 반올림한다(1,2,2 → 1.67 → 2)."""
    videos = [vid(1, day=3, dur=900, views=1), vid(2, day=2, dur=900, views=2), vid(3, day=1, dur=900, views=2)]
    assert compute_metrics(chan(), videos, None, ASOF).avg_views_recent == 2


def test_metrics_zero_regular_gives_none_and_counts_shorts() -> None:
    """일반 영상이 0편이면 평균 None · n_used 0 이고 쇼츠만 센다."""
    videos = [vid(1, dur=60), vid(2, dur=90), vid(3, dur=900, live=True)]
    m = compute_metrics(chan(), videos, None, ASOF)
    assert m.avg_views_recent is None
    assert m.n_used == 0
    assert m.efficiency is None
    assert m.upload_interval_days is None
    assert m.last_upload_at == ""
    assert m.top_video_id == ""
    assert m.long_count == 0
    assert m.short_count == 2


def test_metrics_cutoff_filters_average_window() -> None:
    """cutoff 가 있으면 그 시각 미만 게시 영상만 평균에 쓴다."""
    videos = [vid(i, day=i, dur=900, views=100 * i) for i in range(1, 8)]
    m = compute_metrics(chan(), videos, None, ASOF, cutoff="2026-12-05T00:00:00Z")
    # day 1..4 만 남고 최근 10편 한도 안, 평균(100+200+300+400)/4 = 250
    assert m.n_used == 4
    assert m.avg_views_recent == 250


def test_metrics_efficiency_is_average_over_subscribers() -> None:
    """효율 = 평균 조회수 ÷ 구독자, 소수 3자리."""
    videos = [vid(1, day=1, dur=900, views=1000)]
    assert compute_metrics(chan(4000), videos, None, ASOF).efficiency == 0.25
    assert compute_metrics(chan(3000), videos, None, ASOF).efficiency == 0.333


def test_metrics_efficiency_none_when_subscribers_missing_or_zero() -> None:
    """구독자가 None 이거나 0 이면 효율은 None."""
    videos = [vid(1, day=1, dur=900, views=1000)]
    assert compute_metrics(chan(None), videos, None, ASOF).efficiency is None
    assert compute_metrics(chan(0), videos, None, ASOF).efficiency is None


def test_metrics_upload_interval_is_mean_gap_in_days() -> None:
    """공개 간격 평균: 12-01, 12-03, 12-06 → 간격 2, 3 → 평균 2.5일."""
    videos = [vid(1, day=1, dur=900), vid(2, day=3, dur=900), vid(3, day=6, dur=900)]
    assert compute_metrics(chan(), videos, None, ASOF).upload_interval_days == 2.5


def test_metrics_upload_interval_none_under_two_videos() -> None:
    """쓴 영상이 2편 미만이면 간격은 None."""
    videos = [vid(1, day=1, dur=900)]
    assert compute_metrics(chan(), videos, None, ASOF).upload_interval_days is None


def test_metrics_top_video_is_best_regular_among_all_regular() -> None:
    """top_video 는 일반 영상 전체 중 조회수 최고다(평균 창 밖이어도)."""
    videos = [vid(1, day=1, dur=900, views=99_999)]
    videos += [vid(i, day=i, dur=900, views=10) for i in range(2, 13)]
    m = compute_metrics(chan(), videos, None, ASOF)
    assert m.top_video_id == "v1"
    assert m.top_video_views == 99_999


def test_metrics_last_upload_is_newest_regular() -> None:
    """last_upload_at 은 일반 영상 중 최신 공개일이다."""
    videos = [vid(1, day=2, dur=900), vid(2, day=8, dur=900), vid(3, day=8, dur=60)]
    assert compute_metrics(chan(), videos, None, ASOF).last_upload_at == "2026-12-08T00:00:00Z"


def test_metrics_counts_long_and_short_excluding_live() -> None:
    """long_count 는 일반 영상 수, short_count 는 쇼츠 중 라이브가 아닌 수."""
    videos = [vid(1, dur=900), vid(2, dur=900), vid(3, dur=60), vid(4, dur=60, live=True), vid(5, dur=900, live=True)]
    m = compute_metrics(chan(), videos, None, ASOF)
    assert m.long_count == 2
    assert m.short_count == 1


def test_metrics_short_count_uses_long_ids_when_given() -> None:
    """long_ids 방식이면 long_ids 밖의 영상은 길이와 무관하게 쇼츠 쪽으로 센다."""
    videos = [vid(1, dur=900), vid(2, dur=900)]
    m = compute_metrics(chan(), videos, ["v1"], ASOF)
    assert m.long_count == 1
    assert m.short_count == 1


def test_metrics_rank_none_last_and_ties_by_channel_id() -> None:
    """순위: 평균 내림차순, None 은 맨 뒤, 같으면 channel_id 오름차순."""
    items = [cm("UCzzz", 500), cm("UCnone", None), cm("UCaaa", 500), cm("UCtop", 900)]
    assert [m.channel_id for m in rank(items)] == ["UCtop", "UCaaa", "UCzzz", "UCnone"]


def test_metrics_close_calls_lists_neighbours_within_ratio() -> None:
    """이웃한 순위의 평균 차이가 위쪽 값의 5% 이하인 쌍만 낸다."""
    ranked = [cm("UCa", 1000), cm("UCb", 960), cm("UCc", 900), cm("UCd", None)]
    assert close_calls(ranked) == [("UCa", "UCb")]


def test_metrics_close_calls_custom_ratio_and_skip_none() -> None:
    """비율을 바꾸면 기준이 바뀌고, None 이 낀 쌍은 건너뛴다."""
    ranked = [cm("UCa", 1000), cm("UCb", 900), cm("UCc", None)]
    assert close_calls(ranked, ratio=0.1) == [("UCa", "UCb")]
    assert close_calls(ranked) == []


def test_metrics_total_is_exact_sum_and_rank_uses_total() -> None:
    """총 조회수는 쓴 영상 조회수의 정확한 합이고, 순위는 평균이 아니라 총 조회수로 매긴다."""
    # 가짜 채널 A: 영상 2편 합 3000(평균 1500) · 가짜 채널 B: 영상 4편 합 2800(평균 700)
    a = compute_metrics(chan(), [vid(1, views=1000), vid(2, views=2000)], None, ASOF)
    assert a.total_views_recent == 3000
    assert a.avg_views_recent == 1500
    b_videos = [vid(i, day=i, views=700) for i in range(1, 5)]
    b_stats = ChannelStats(
        channel_id="UC" + "c" * 22,
        title="가짜 B",
        description="",
        subscribers=1000,
        view_count=0,
        video_count=0,
        published_at="2020-01-01T00:00:00Z",
        country="",
    )
    b = compute_metrics(b_stats, b_videos, None, ASOF)
    assert b.total_views_recent == 2800
    # 평균은 A 가 높지만 총 조회수는 B 가 높으니 B 가 1위다
    a_m = ChannelMetrics(channel_id="UC" + "a" * 22, asof=ASOF, avg_views_recent=1500, n_used=2, total_views_recent=3000)
    b_m = ChannelMetrics(channel_id="UC" + "d" * 22, asof=ASOF, avg_views_recent=1200, n_used=2, total_views_recent=2400)
    ranked = rank([a_m, b_m])
    assert [m.channel_id for m in ranked] == [a_m.channel_id, b_m.channel_id]


def test_metrics_total_none_when_no_regular_video() -> None:
    """일반 영상이 없으면 총 조회수도 None 이다."""
    m = compute_metrics(chan(), [vid(1, dur=60)], None, ASOF)
    assert m.total_views_recent is None
