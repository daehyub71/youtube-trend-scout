"""pipeline.review 테스트 — 출연 확인 우선순위 · 제외 줄 유지 · 운영자 target · 정렬.

가짜 자료만 쓴다(가짜 채널 이름 · 가짜 ID).
"""

from __future__ import annotations

import pathlib
from typing import Any

import pytest

from pipeline.attributes import SelfTag
from pipeline.models import ChannelMetrics, ChannelStats, VideoStats
from pipeline.review import eligible_channels, episode_status, review_queue
from pipeline.store import Store

CH_A = "UCfakeAAAAAAAAAAAAAAAAAA"
CH_B = "UCfakeBBBBBBBBBBBBBBBBBB"
CH_C = "UCfakeCCCCCCCCCCCCCCCCCC"
CH_D = "UCfakeDDDDDDDDDDDDDDDDDD"
ASOF = "2026-12-10T00:00:00Z"
NOW = "2026-12-10T01:00:00Z"
EPISODE: dict[str, Any] = {
    "key": "hiking-female",
    "topic": "hiking",
    "title": "가짜 편",
    "conditions": {"gender": "female"},
    "active_days": 90,
}
EPISODES = {"hiking-female": EPISODE}
TOPICS: dict[str, Any] = {"hiking": {"keywords": ["등산"], "min_fit": 0.2}}


@pytest.fixture
def store(tmp_path: pathlib.Path) -> Store:
    """tmp 경로에 새 저장소를 열어 준다."""
    s = Store(tmp_path / "review.sqlite")
    yield s
    s.close()


def _add_channel(
    store: Store,
    cid: str,
    title: str,
    asof: str = ASOF,
    avg: int = 1000,
    last_upload: str = "2026-12-08T00:00:00Z",
) -> None:
    """가짜 채널 한 개를 주제 · 지표 · 영상 제목과 함께 넣는다."""
    store.upsert_channel(cid, title, "", "", "api", NOW)
    store.link_topic(cid, "hiking", "가짜 검색어", NOW)
    store.add_channel_snapshot(
        ChannelStats(cid, title, "", 5000, 100000, 50, "2020-01-01T00:00:00Z", ""), asof
    )
    store.save_metrics(
        ChannelMetrics(
            channel_id=cid,
            asof=asof,
            avg_views_recent=avg,
            n_used=5,
            last_upload_at=last_upload,
        )
    )
    videos = [
        VideoStats(f"{cid[-4:]}v{i}", cid, f"등산 브이로그 {i}", "2026-12-08T00:00:00Z",
                   600, avg, 1, None, False)
        for i in range(3)
    ]
    store.add_video_snapshots(videos, asof)


def _auto_female(store: Store, cid: str) -> None:
    """가짜 근거로 여성 본인 표현 태그를 auto 로 넣는다."""
    store.replace_self_tags(
        cid,
        [SelfTag("gender", "female", "가짜 근거 여자 등산", "channel_title")],
        NOW,
    )


def test_review_operator_decision_beats_inactive_and_self_tag(store: Store) -> None:
    """운영자 결정이 있으면 그것이 이긴다(휴면 · 본인 표현보다 앞)."""
    _add_channel(store, CH_A, "가짜 A", last_upload="2026-01-01T00:00:00Z")
    _auto_female(store, CH_A)
    store.set_eligibility(CH_A, "hiking-female", "target", "", NOW)
    assert episode_status(store, CH_A, EPISODE) == ("target", "operator")


def test_review_operator_skip_beats_self_tag(store: Store) -> None:
    """운영자가 skip 으로 정하면 본인 표현이 맞아도 skip."""
    _add_channel(store, CH_A, "가짜 A")
    _auto_female(store, CH_A)
    store.set_eligibility(CH_A, "hiking-female", "skip", "", NOW)
    assert episode_status(store, CH_A, EPISODE) == ("skip", "operator")


def test_review_inactive_beats_self_tag(store: Store) -> None:
    """마지막 일반 영상이 active_days 를 넘게 지났으면 휴면으로 skip."""
    _add_channel(store, CH_A, "가짜 A", last_upload="2026-01-01T00:00:00Z")
    _auto_female(store, CH_A)
    assert episode_status(store, CH_A, EPISODE) == ("skip", "inactive")


def test_review_self_tag_target_and_rejected_is_no_evidence(store: Store) -> None:
    """auto 본인 표현이 조건과 맞으면 target, 거절된 태그는 근거가 안 된다."""
    _add_channel(store, CH_A, "가짜 A")
    _auto_female(store, CH_A)
    assert episode_status(store, CH_A, EPISODE) == ("target", "self_tag")

    _add_channel(store, CH_B, "가짜 B")
    _auto_female(store, CH_B)
    store.set_tag_status(CH_B, "gender", "female", "rejected", NOW)
    assert episode_status(store, CH_B, EPISODE) == ("unconfirmed", "no_evidence")


def test_review_queue_keeps_dropped_rows_and_orders(store: Store) -> None:
    """제외(stale) 줄도 빼지 않고, 순위 줄 뒤에 평균 조회수 내림차순으로 붙인다."""
    _add_channel(store, CH_A, "가짜 A", avg=5000)
    _add_channel(store, CH_B, "가짜 B", avg=3000)
    _add_channel(store, CH_C, "가짜 C 지난 날", asof="2026-12-01T00:00:00Z", avg=9000)
    _add_channel(store, CH_D, "가짜 D 지난 날", asof="2026-12-01T00:00:00Z", avg=100)

    queue = review_queue(store, "hiking-female", EPISODES, TOPICS)

    assert [r["channel_id"] for r in queue] == [CH_A, CH_B, CH_C, CH_D]
    assert [r["rank"] for r in queue] == [1, 2, None, None]
    assert queue[2]["dropped"] == "stale"
    assert queue[0]["channel_url"] == "https://www.youtube.com/channel/" + CH_A
    assert len(queue[0]["recent_titles"]) == 3


def test_review_eligible_includes_dropped_only_when_operator_target(store: Store) -> None:
    """운영자가 target 으로 정한 제외 채널은 포함, 본인 표현만 있는 제외 채널은 뺀다."""
    _add_channel(store, CH_A, "가짜 A", avg=5000)
    _auto_female(store, CH_A)
    _add_channel(store, CH_C, "가짜 C 지난 날", asof="2026-12-01T00:00:00Z")
    _auto_female(store, CH_C)
    assert eligible_channels(store, "hiking-female", EPISODES, TOPICS) == [CH_A]

    store.set_eligibility(CH_C, "hiking-female", "target", "운영자 확인", NOW)
    assert eligible_channels(store, "hiking-female", EPISODES, TOPICS) == [CH_A, CH_C]
