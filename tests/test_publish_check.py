"""pipeline.publish_check 테스트 — 공개 전 검사 4가지와 문구에 연락처 값이 없는지.

가짜 자료만 쓴다.
"""

from __future__ import annotations

import pathlib
from typing import Any

import pytest

from pipeline.attributes import SelfTag
from pipeline.models import ChannelMetrics
from pipeline.publish_check import check_public, check_reports, check_site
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


def _report(**overrides: Any) -> dict[str, Any]:
    """가짜 주간 리포트 한 주(숫자 없음, growth null)."""
    base: dict[str, Any] = {
        "week": "2026-W51",
        "title": "채널 레이더 주간 · 12월 셋째 주",
        "published": "2026-12-17",
        "period": {"start": "2026-12-14", "end": "2026-12-20"},
        "note": "x",
        "topics": [
            {
                "key": "hiking", "name": "등산",
                "buzz": {"text": "화제입니다.", "videos": [
                    {"video_id": "v1", "title": "제목", "channel_id": CH_A, "channel_title": "가",
                     "summary": "요약", "url": "https://www.youtube.com/watch?v=v1"}]},
                "clusters": [],
                "new_channels": [{"channel_id": CH_A, "title": "가", "avatar_url": "https://img.test/a.jpg"}],
                "signals": {
                    "naver": {"source": "네이버", "keyword": "등산", "points": [["2026-12-07", 31.5]]},
                    "news": [{"title": "기사", "url": "https://news.example.test/a", "source": "신문",
                              "published": "2026-12-16"}],
                },
                "growth": None,
            }
        ],
    }
    base.update(overrides)
    return base


def test_publish_check_report_clean_passes() -> None:
    """숫자 없는 리포트(네이버 점 제외)는 통과한다."""
    assert check_reports({"reports/2026-12/hiking.json": _report()}) == []


def test_publish_check_report_growth_must_be_null() -> None:
    """growth 가 null 이 아니면 문제."""
    data = _report()
    data["topics"][0]["growth"] = 1.2
    assert any("growth" in p for p in check_reports({"reports/2026-12/hiking.json": data}))


def test_publish_check_report_rejects_rank_and_views_keys() -> None:
    """순위 · 조회수 키가 있으면 문제."""
    data = _report()
    data["topics"][0]["new_channels"][0]["rank"] = 1
    problems = check_reports({"reports/2026-12/hiking.json": data})
    assert any(".rank" in p for p in problems)


def test_publish_check_report_rejects_non_youtube_video_url() -> None:
    """영상 주소는 유튜브 watch 만, 기사 주소는 https 만."""
    data = _report()
    data["topics"][0]["buzz"]["videos"][0]["url"] = "https://example.test/v1"
    data["topics"][0]["signals"]["news"][0]["url"] = "http://news.example.test/a"
    problems = check_reports({"reports/2026-12/hiking.json": data})
    assert any("영상 주소" in p for p in problems)
    assert any("기사 주소" in p for p in problems)


def test_publish_check_site_allows_null_growth_in_report_only(tmp_path: pathlib.Path) -> None:
    """수락 전에도 리포트의 growth null 은 check_site 를 통과하고, 다른 파일의 growth 는 막힌다."""
    store = Store(tmp_path / "pc.sqlite")
    try:
        files = {"reports/2026-12/hiking.json": _report(), "site.json": {"growth": None}}
        allowed = {"reports/2026-12/hiking.json": {CH_A}}
        problems = check_site(files, store, allowed, ranking_public=False)
    finally:
        store.close()
    assert not any("reports/" in p and "growth" in p for p in problems)
    assert any(p.startswith("site.json.growth") for p in problems)


def test_publish_check_site_news_url_digits_are_not_account(tmp_path: pathlib.Path) -> None:
    """기사 주소의 긴 기사 번호는 계좌번호로 보지 않고, 주소 안 이메일은 막는다(12-17 실제 탈락)."""
    data = _report()
    news = data["topics"][0]["signals"]["news"]
    news[0]["url"] = "https://news.example.test/view/?no=20261217080018"
    news.append({"title": "기사2", "url": "https://news.example.test/a?mail=someone@example.com",
                 "source": "신문", "published": "2026-12-16"})
    store = Store(tmp_path / "pc.sqlite")
    try:
        problems = check_site({"reports/2026-12/hiking.json": data}, store,
                              {"reports/2026-12/hiking.json": {CH_A}}, ranking_public=False)
    finally:
        store.close()
    assert not any("news[0]" in p for p in problems)
    assert any("news[1].url" in p and "연락처" in p for p in problems)


def _issue(**overrides: Any) -> dict[str, Any]:
    """가짜 월간호 한 호(숫자는 네이버 점에만, growth null)."""
    base: dict[str, Any] = {
        "schema": "monthly/1",
        "month": "2027-01",
        "topic": {"key": "hiking", "name": "등산"},
        "title": "등산 · 2027년 1월호(시험)",
        "test": True,
        "published": "2027-02-02",
        "period": {"start": "2027-01-01", "end": "2027-01-31"},
        "note": "x",
        "weeks": [
            {
                "week": "2027-W01",
                "buzz": {"text": "화제입니다.", "videos": [
                    {"video_id": "v1", "title": "제목", "channel_id": CH_A, "channel_title": "가",
                     "summary": "요약", "url": "https://www.youtube.com/watch?v=v1"}]},
                "clusters": [{"label": "묶음", "summary": "", "videos": [
                    {"video_id": "v2", "title": "제목2", "channel_id": CH_A, "channel_title": "가",
                     "summary": "요약2", "url": "https://www.youtube.com/watch?v=v2"}]}],
            }
        ],
        "new_channels": [{"channel_id": CH_A, "title": "가", "avatar_url": None}],
        "signals": {
            "naver": {"source": "네이버", "keyword": "등산", "points": [["2026-12-07", 31.5]]},
            "news": [{"title": "기사", "url": "https://news.example.test/a", "source": "신문",
                      "published": "2027-01-16"}],
        },
        "growth": None,
    }
    base.update(overrides)
    return base


def test_publish_check_monthly_issue_passes() -> None:
    """월간호 한 호는 숫자(네이버 점) 외에 숫자가 없으면 통과한다."""
    assert check_reports({"reports/2027-01/hiking.json": _issue()}) == []


def test_publish_check_monthly_issue_rejects_views_in_week() -> None:
    """월간호 주 구역에 조회수 키가 들어오면 문제."""
    data = _issue()
    data["weeks"][0]["clusters"][0]["videos"][0]["view_count"] = 1234
    problems = check_reports({"reports/2027-01/hiking.json": data})
    assert any("view_count" in p for p in problems)


def test_publish_check_monthly_index_passes() -> None:
    """월간 색인({"issues": [...]})은 숫자 없이 통과한다."""
    index = {"issues": [{"month": "2027-01", "topic": "hiking", "name": "등산",
                         "title": "등산 · 2027년 1월호(시험)", "published": "2027-02-02", "test": True}]}
    assert check_reports({"reports/index.json": index}) == []
