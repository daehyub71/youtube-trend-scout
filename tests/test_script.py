"""script 테스트 — 숫자 문장 · 편 소개 · 아웃트로 · 조립 · 이름 정리. 가짜 자료만 쓴다."""

from __future__ import annotations

from typing import Any

import pytest

from pipeline.schema import (
    EPISODE_SCHEMA,
    SCRIPT_SCHEMA,
    Episode,
    EpisodeChannel,
    ScriptCard,
    VideoRef,
)
from pipeline.script import (
    assemble,
    card_text,
    display_name,
    intro_text,
    numbers_sentence,
    outro_text,
)

IDS = ["UC" + c * 22 for c in "ABC"]


def _video(title: str = "가짜 영상 제목", views: int = 22400) -> VideoRef:
    return VideoRef(video_id="v1", title=title, views=views, published_at="2024-01-01T00:00:00Z")


def _channel(rank: int, cid: str, *, subs: int | None = 23300, top: VideoRef | None = None) -> EpisodeChannel:
    return EpisodeChannel(
        rank=rank,
        channel_id=cid,
        title=f"가짜채널{rank} FakeChannel{rank}",
        handle="",
        url=f"https://www.youtube.com/channel/{cid}",
        subscribers=subs,
        total_views=41274,
        video_count=50,
        long_count=40,
        short_count=10,
        avg_views_recent=22400,
        n_used=10,
        recent_video_ids=[],
        efficiency=0.9,
        upload_interval_days=7.0,
        top_video=top,
        first_video_at="2018-01-01T00:00:00Z",
        channel_created_at="2017-06-01T00:00:00Z",
        last_upload_at="2026-12-01T00:00:00Z",
        eligible_reason="operator",
    )


def _episode(channels: list[EpisodeChannel]) -> Episode:
    return Episode(
        schema=EPISODE_SCHEMA,
        key="hiking-female",
        title="가짜 TOP10 테스트 편",
        asof="2026-12-15T00:00:00Z",
        criteria={"metric": "최근 일반 영상 평균 조회수", "exclude": "쇼츠"},
        channels=channels,
    )


def _card(rank: int, cid: str) -> ScriptCard:
    return ScriptCard(
        channel_id=cid,
        rank=rank,
        features=["가짜특징", "테스트태그", "예시표현"],
        body="가짜 소개 문장입니다. 두 번째 문장입니다.",
        numbers="숫자 문장.",
        recommend="산 길을 걷고 싶다면 보기 좋습니다.",
    )


def test_script_numbers_sentence_full() -> None:
    """구독자 · 평균 · 누적 · 편수 · 최고 영상이 고정 틀로 들어간다."""
    top = _video(title="가짜 영상 제목", views=41274)
    text = numbers_sentence(_channel(1, IDS[0], subs=23300, top=top))
    assert text == (
        "구독자 2만 3천3백명, 최근 일반 영상 10편 평균 조회수 2만 2천4백회. "
        "누적 조회수 4만 1천3백회, 일반 영상 40편과 쇼츠 10편을 올렸습니다. "
        "최고 인기 영상은 「가짜 영상 제목」, 4만 1천3백회입니다."
    )


def test_script_numbers_sentence_hidden_subscribers_and_no_top() -> None:
    """구독자 비공개면 그 문구, 최고 영상이 없으면 그 문장을 뺀다."""
    text = numbers_sentence(_channel(2, IDS[0], subs=None, top=None))
    assert text.startswith("구독자 수는 비공개입니다. 최근 일반 영상 10편 평균 조회수 2만 2천4백회.")
    assert "최고 인기 영상" not in text


def test_script_numbers_sentence_cuts_long_title_to_40() -> None:
    """최고 영상 제목은 40자로 자른다."""
    long_title = "가" * 60
    text = numbers_sentence(_channel(1, IDS[0], top=_video(title=long_title)))
    assert "가" * 40 + "」" in text
    assert "가" * 41 not in text


def test_script_intro_text_names_episode_and_criteria() -> None:
    """인트로는 편 제목 · 기준일 · 기준을 말한다."""
    ep = _episode([_channel(1, IDS[0])])
    text = intro_text(ep)
    assert text == (
        "가짜 TOP10 테스트 편. 2026년 12월 15일 현재, 최근 일반 영상 평균 조회수(쇼츠) 기준으로 "
        "자체 집계한 순위입니다. 10위부터 만나 보시죠."
    )


def test_script_outro_text_mentions_method_and_comment_request() -> None:
    """아웃트로는 기준 재고지 · 공식 순위가 아님 · 댓글 요청을 담는다."""
    text = outro_text(_episode([_channel(1, IDS[0])]))
    assert "최근 일반 영상 평균 조회수" in text
    assert "YouTube 공식 순위가 아니라 공개 수치로 직접 집계한 결과입니다" in text
    assert "댓글" in text


def test_script_display_name_strips_latin_tail() -> None:
    """한글 뒤 공백 + 라틴 문자 꼬리를 뗀다. 한글이 없으면 그대로."""
    assert display_name("가짜산 FakeSan") == "가짜산"
    assert display_name("가짜산") == "가짜산"
    assert display_name("FakeOnly") == "FakeOnly"


def test_script_assemble_orders_cards_from_tenth_to_first() -> None:
    """카드는 10위 → 1위 순서로 만든다."""
    chans = [_channel(r, "UC" + str(r) * 22) for r in (1, 2, 3)]
    written: dict[str, dict[str, Any]] = {
        c.channel_id: {
            "features": ["가짜특징", "테스트태그", "예시표현"],
            "body": "가짜 소개 문장입니다. 두 번째 문장입니다.",
            "recommend": "산 길을 걷고 싶다면 보기 좋습니다.",
        }
        for c in chans
    }
    script = assemble(_episode(chans), written)
    assert script.schema == SCRIPT_SCHEMA
    assert script.episode_key == "hiking-female"
    assert [c.rank for c in script.cards] == [3, 2, 1]
    assert script.intro.startswith("가짜 TOP10 테스트 편.")
    assert script.outro


def test_script_assemble_missing_written_raises() -> None:
    """글이 없는 채널이 있으면 ValueError."""
    chans = [_channel(1, IDS[0]), _channel(2, IDS[1])]
    written = {IDS[0]: {"features": ["a", "b", "c"], "body": "x", "recommend": "y"}}
    with pytest.raises(ValueError):
        assemble(_episode(chans), written)


def test_script_card_text_joins_rank_name_body_numbers_recommend() -> None:
    """낭독 전체: 순위 · 이름(영어 병기 제외) · 소개 · 숫자 · 추천."""
    ch = _channel(4, IDS[0])
    card = ScriptCard(
        channel_id=IDS[0],
        rank=4,
        features=["가", "나", "다"],
        body="본문입니다.",
        numbers="숫자 문장.",
        recommend="추천 문장입니다.",
    )
    text = card_text(card, ch)
    assert text == "4위는 가짜채널4입니다. 본문입니다. 숫자 문장. 추천 문장입니다."


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("[SUB]저질체력도 가능한 지리산 천왕봉 당일치기!!  도전해보세요!", "저질체력도 가능한 지리산 천왕봉 당일치기!! 도전해보세요!"),
        ("[sub] 혼자 산에서 자고 온다고?", "혼자 산에서 자고 온다고?"),
        ("나홀로 통영 끝 섬에서 텐트 하나로 살아보자 /노상샤워 ㄷㄷ", "나홀로 통영 끝 섬에서 텐트 하나로 살아보자, 노상샤워"),
        ("인구 0명 마을이 실존한다구요?ㅣ인구소멸", "인구 0명 마을이 실존한다구요? 인구소멸"),
        (
            "☔️ 엄청난 폭우 속 나홀로 미니멀 차박캠핑. 갈치조림에 소주한잔. 스포티지 차박. 차박텐트. 꼬리텐트.",
            "엄청난 폭우 속 나홀로 미니멀 차박캠핑. 갈치조림에 소주한잔",
        ),
        ("바다가 보이는 카페에서 알바하며 남해한달살기 일주일차 브이로그ㅣ국내여행ㅣ", "바다가 보이는 카페에서 알바하며 남해한달살기 일주일차 브이로그, 국내여행"),
    ],
)
def test_script_spoken_title_cleans_tags_and_cuts_at_boundary(raw: str, expected: str) -> None:
    """낭독용 제목: [SUB] 같은 꼬리표 · 자음 · 그림 문자를 떼고, 길면 구절 경계에서 자른다."""
    from pipeline.script import spoken_title

    assert spoken_title(raw) == expected
