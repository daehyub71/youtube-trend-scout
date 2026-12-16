"""주제 규칙 테스트 — 접미 제외 · 경쟁 주제 · 운영자 제외 · 올해 긴 영상 수 · 편 조건. 가짜 자료만 쓴다."""

from __future__ import annotations

import pathlib

from pipeline.metrics import title_matches, topic_fit, topic_long_count, year_start_utc
from pipeline.models import ChannelMetrics, VideoStats
from pipeline.review import episode_status
from pipeline.snapshot import ranking_table
from pipeline.store import Store

ASOF = "2026-12-15T00:00:00Z"
NOW = "2026-12-01T00:00:00Z"
KEYS = ["등산", "산행"]
SUFFIX = ["산", "봉"]
EXCL = ["부산", "재산", "하산", "산봉"]
COMPETE = ["캠핑", "백패킹"]
CH_HIT = "UC" + "1" * 22
CH_COMPETE = "UC" + "2" * 22
CH_OPER = "UC" + "3" * 22


def test_topic_rules_suffix_exclude_blocks_common_words() -> None:
    """부산 · 재산 같은 제외 토큰은 접미 낱말이어도 일치하지 않고, 설악산은 일치한다."""
    assert title_matches("부산 여행", [], SUFFIX, EXCL) is False
    assert title_matches("재산 이야기", [], SUFFIX, EXCL) is False
    assert title_matches("설악산 케이블카", [], SUFFIX, EXCL) is True


def test_topic_rules_suffix_needs_two_chars() -> None:
    """한 글자 토큰 '산' 은 접미 낱말로 일치하지 않는다."""
    assert title_matches("산 이야기", [], SUFFIX, EXCL) is False


def test_topic_rules_topic_fit_passes_suffix_exclude() -> None:
    """topic_fit 이 suffix_exclude 를 받아 적용한다."""
    assert topic_fit(["부산 여행", "설악산 케이블카"], [], SUFFIX, EXCL) == 0.5


def test_topic_rules_topic_long_count_counts_this_year_long_topic_only() -> None:
    """올해 공개 · 긴 영상 · 주제 일치 · 경쟁 주제 없음 조건을 모두 맞는 영상만 센다."""
    videos = [
        VideoStats("a", CH_HIT, "등산 브이로그 긴 것", "2026-03-01T00:00:00Z", 1200, 1, None, None, False),
        VideoStats("b", CH_HIT, "등산 쇼츠", "2026-03-02T00:00:00Z", 30, 1, None, None, False),
        VideoStats("c", CH_HIT, "캠핑 등산", "2026-03-03T00:00:00Z", 900, 1, None, None, False),
        VideoStats("d", CH_HIT, "등산 작년 영상", "2025-03-03T00:00:00Z", 900, 1, None, None, False),
        VideoStats("e", CH_HIT, "등산 라이브", "2026-04-01T00:00:00Z", 900, 1, None, None, True),
        VideoStats("f", CH_HIT, "요리 긴 영상", "2026-04-02T00:00:00Z", 900, 1, None, None, False),
    ]
    since = year_start_utc("2026-12-16T00:00:00Z")
    count = topic_long_count(videos, None, KEYS, SUFFIX, EXCL, COMPETE, since)
    assert count == 1


def test_topic_rules_year_start_is_seoul_new_year() -> None:
    """서울 1월 1일 00:00 은 전년 12월 31일 15:00 UTC 다."""
    assert year_start_utc("2026-12-16T00:00:00Z") == "2025-12-31T15:00:00Z"
    assert year_start_utc("2026-01-01T00:00:00Z") == "2025-12-31T15:00:00Z"


def test_topic_rules_empty_conditions_is_auto_target(tmp_path: pathlib.Path) -> None:
    """조건이 비어 있으면 자동 대상(target · auto)이다."""
    with Store(tmp_path / "t.sqlite") as store:
        store.upsert_channel(CH_HIT, "가짜", "", "", "test", NOW)
        status = episode_status(store, CH_HIT, {"conditions": {}, "active_days": 0})
    assert status == ("target", "auto")


def _seed(store: Store, cid: str, titles: list[str], avg: int) -> None:
    """채널 하나에 제목 영상 스냅샷과 지표를 넣는다."""
    store.upsert_channel(cid, f"가짜 {cid[:4]}", "", "", "test", NOW)
    store.link_topic(cid, "hiking", "q", NOW)
    videos = [
        VideoStats(f"{cid[-4:]}v{i}", cid, t, f"2026-12-0{i + 1}T00:00:00Z", 600, 10, None, None, False)
        for i, t in enumerate(titles)
    ]
    store.add_video_snapshots(videos, NOW)
    store.save_metrics(ChannelMetrics(cid, ASOF, avg, 1))


def test_topic_rules_ranking_drops_other_topic_channels(tmp_path: pathlib.Path) -> None:
    """캠핑 제목이 등산 제목보다 많으면 other_topic 으로 뺀다."""
    with Store(tmp_path / "r.sqlite") as store:
        _seed(store, CH_HIT, ["등산 A", "등산 B"], 1000)
        _seed(store, CH_COMPETE, ["캠핑 A", "캠핑 B", "등산 C"], 5000)
        rows = ranking_table("hiking", store, keywords=KEYS, min_fit=0.0, compete_keywords=COMPETE)
    by_id = {r["channel_id"]: r for r in rows}
    assert by_id[CH_HIT]["dropped"] is None
    assert by_id[CH_COMPETE]["dropped"] == "other_topic"


def test_topic_rules_ranking_drops_operator_excluded(tmp_path: pathlib.Path) -> None:
    """운영자가 주제 제외로 표시한 채널은 operator_excluded 로 뺀다."""
    with Store(tmp_path / "r.sqlite") as store:
        _seed(store, CH_OPER, ["등산 A"], 1000)
        store.exclude_from_topic(CH_OPER, "hiking", "테스트 사유", NOW)
        assert store.is_topic_excluded(CH_OPER, "hiking") is True
        rows = ranking_table("hiking", store, keywords=KEYS)
        assert rows[0]["dropped"] == "operator_excluded"
        store.include_in_topic(CH_OPER, "hiking")
        assert store.is_topic_excluded(CH_OPER, "hiking") is False
        rows = ranking_table("hiking", store, keywords=KEYS)
    assert rows[0]["dropped"] is None
