"""pipeline.publish_check 테스트 — 공개 전 검사 4가지와 문구에 연락처 값이 없는지.

가짜 자료만 쓴다.
"""

from __future__ import annotations

import pathlib
from typing import Any

import pytest

from pipeline.attributes import SelfTag
from pipeline.models import ChannelMetrics
from pipeline.publish_check import check_public
from pipeline.store import Store

CH_A = "UCfakeAAAAAAAAAAAAAAAAAA"
CH_B = "UCfakeBBBBBBBBBBBBBBBBBB"
NOW = "2026-12-10T01:00:00Z"
EPISODES: dict[str, Any] = {
    "hiking-female": {"topic": "hiking", "conditions": {"gender": "female"}, "active_days": 90}
}
TOPICS: dict[str, Any] = {"hiking": {"keywords": ["등산"], "min_fit": 0.0}}


@pytest.fixture
def store(tmp_path: pathlib.Path) -> Store:
    """tmp 경로에 새 저장소를 열어 준다. CH_A 만 출연 대상(본인 표현 auto)."""
    s = Store(tmp_path / "publish.sqlite")
    s.upsert_channel(CH_A, "가짜 A", "", "", "api", NOW)
    s.link_topic(CH_A, "hiking", "검색", NOW)
    s.upsert_channel(CH_B, "가짜 B", "", "", "api", NOW)
    s.link_topic(CH_B, "hiking", "검색", NOW)
    for cid in (CH_A, CH_B):
        s.save_metrics(ChannelMetrics(channel_id=cid, asof=NOW, avg_views_recent=1000, n_used=5,
                                      last_upload_at=NOW))
    s.replace_self_tags(
        CH_A, [SelfTag("gender", "female", "가짜 근거 여자", "channel_title")], NOW
    )
    yield s
    s.close()


def _data(extra_b: dict[str, Any] | None = None) -> dict[str, Any]:
    """공개하려는 가짜 자료. CH_B 는 기본적으로 대상이 아니다."""
    channels: list[dict[str, Any]] = [
        {"channel_id": CH_A, "attributes": [{"attr": "gender", "value": "female"}]}
    ]
    if extra_b is not None:
        channels.append(extra_b)
    return {"title": "가짜 편", "channels": channels}


def test_publish_check_passes_clean_data(store: Store) -> None:
    """대상 채널 · 본인 표현 속성만 있는 자료는 통과한다."""
    assert check_public(_data(), store, "hiking-female", EPISODES, TOPICS) == []


def test_publish_check_flags_channel_not_eligible(store: Store) -> None:
    """대상이 아닌 채널이 들어 있으면 채널 ID 와 경로를 알려 준다."""
    data = _data({"channel_id": CH_B, "attributes": []})
    problems = check_public(data, store, "hiking-female", EPISODES, TOPICS)
    assert len(problems) == 1
    assert CH_B in problems[0]
    assert "$.channels[1]" in problems[0]


def test_publish_check_flags_attribute_without_public_tag(store: Store) -> None:
    """공개 태그에 없는 (attr, value) 가 있으면 경로를 알려 준다."""
    data: dict[str, Any] = {
        "channels": [
            {"channel_id": CH_A, "attributes": [{"attr": "gender", "value": "male"}]}
        ]
    }
    problems = check_public(data, store, "hiking-female", EPISODES, TOPICS)
    assert problems == [f"$.channels[0].attributes[0]: {CH_A} 공개 태그에 없는 속성"]


def test_publish_check_flags_contact_without_echoing_value(store: Store) -> None:
    """문자열에 연락처가 남아 있으면 문제, 문구에는 연락처 값이 없다."""
    data = _data()
    data["note"] = "문의 sample.user@example.com 또는 010-1234-5678"
    problems = check_public(data, store, "hiking-female", EPISODES, TOPICS)
    assert len(problems) == 1
    assert "$.note" in problems[0]
    assert "sample.user@example.com" not in problems[0]
    assert "010-1234-5678" not in problems[0]


def test_publish_check_flags_ai_inferred_marks(store: Store) -> None:
    """source 가 ai 이거나 inferred 키가 있으면 문제."""
    data = _data()
    data["channels"][0]["source"] = "ai"
    data["channels"][0]["inferred"] = {"gender": "female"}
    problems = check_public(data, store, "hiking-female", EPISODES, TOPICS)
    assert any("$.channels[0].source" in p for p in problems)
    assert any("$.channels[0].inferred" in p for p in problems)
