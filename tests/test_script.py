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
    CLOSING_SENTENCE,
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
        total_views_recent=22400,  # 테스트 자료: 합계는 평균과 같은 값으로 둔다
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
        criteria={"metric": "최근 일반 영상 총 조회수", "exclude": "쇼츠"},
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
        "구독자 2만 3천3백명, 최근 일반 영상 10편 총 조회수 2만 2천4백회. "
        "누적 조회수 4만 1천3백회, 일반 영상 40편과 쇼츠 10편을 올렸습니다. "
        "최고 인기 영상은 「가짜 영상 제목」, 4만 1천3백회입니다."
    )


def test_script_numbers_sentence_hidden_subscribers_and_no_top() -> None:
    """구독자 비공개면 그 문구, 최고 영상이 없으면 그 문장을 뺀다."""
    text = numbers_sentence(_channel(2, IDS[0], subs=None, top=None))
    assert text.startswith("구독자 수는 비공개입니다. 최근 일반 영상 10편 총 조회수 2만 2천4백회.")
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
        "가짜 TOP10 테스트 편. 2026년 12월 15일 현재, 최근 일반 영상 총 조회수(쇼츠) 기준으로 "
        "자체 집계한 순위입니다. 10위부터 만나 보시죠."
    )


def test_script_outro_text_mentions_method_and_comment_request() -> None:
    """아웃트로는 기준 재고지 · 공식 순위가 아님 · 댓글 요청을 담는다."""
    text = outro_text(_episode([_channel(1, IDS[0])]))
    assert "최근 일반 영상 총 조회수" in text
    assert "YouTube 공식 순위가 아니라 공개 수치로 직접 집계한 결과입니다" in text
    assert "댓글" in text
    # 편 조건이 없으면 대상 문장 · 긴 영상 설명은 넣지 않는다
    assert "대상은" not in text
    assert "3분" not in text


def test_script_outro_text_discloses_ai_and_explains_conditions() -> None:
    """아웃트로는 AI 활용 사실 · 대상 조건 · 긴 영상 뜻 · 순위 기준을 밝힌다(D43)."""
    ep = _episode([_channel(1, IDS[0])])
    ep.criteria["conditions"] = "올해 올린 긴 영상 중 가짜산 영상 10편 이상 · 최근 90일 안에 일반 영상 공개"
    text = outro_text(ep)
    assert text.startswith("이 영상도 AI를 활용해 만들었습니다.")
    assert "숫자와 순위는 YouTube 공개 수치로 직접 계산했습니다" in text
    assert "대상은 올해 올린 긴 영상 중 가짜산 영상 10편 이상, 최근 90일 안에 일반 영상 공개 채널입니다." in text
    assert "긴 영상은 쇼츠가 아닌 일반 영상입니다." in text
    assert "3분" not in text
    assert "순위 기준은 최근 일반 영상 총 조회수(쇼츠)입니다." in text
    assert text.endswith("다음 편에서 다뤘으면 하는 주제는 댓글로 남겨 주세요.")


def test_script_display_name_strips_latin_tail() -> None:
    """한글 뒤 공백 + 라틴 문자 꼬리를 뗀다. 한글이 없으면 그대로."""
    assert display_name("가짜산 FakeSan") == "가짜산"
    assert display_name("가짜산") == "가짜산"
    assert display_name("FakeOnly") == "FakeOnly"


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        # 한글을 낱말로 자르지 않는다(\w 가 한글을 받던 결함)
        ("가짜팀장의 AI 공략집", "가짜팀장의 AI 공략집"),
        ("가짜커, 돈이되는 AI와 이커머스", "가짜커, 돈이되는 AI와 이커머스"),
        # 끝 라틴 약어(대문자 3글자 이하)는 남긴다
        ("가짜코끼리 AI", "가짜코끼리 AI"),
        ("가짜선생 TV", "가짜선생 TV"),
        # 라틴 꼬리(ASCII 글자)는 뗀다
        ("가짜연 GAJJAYEON", "가짜연"),
        ("가짜미르 Fakemir", "가짜미르"),
        ("가짜코딩 FakeCoding", "가짜코딩"),
        ("가짜폰 판매왕 가짜킴 Fake Kim", "가짜폰 판매왕 가짜킴"),
        # 구분 기호 뒤는 버린다(첫 토막만)
        ("가짜 AI 입문노트 | 가짜노", "가짜 AI 입문노트"),
        ("Fake Choi | 가짜해커 라이프", "Fake Choi"),
        ("가짜플립 - LLM 코딩", "가짜플립"),
        ("가짜엑셀 l 엑셀 강의 대표채널", "가짜엑셀"),
        ("가짜의 실행 비즈니스 | AI 에이전트", "가짜의 실행 비즈니스"),
        # 끝 괄호 꼬리는 뗀다
        ("가짜재미코딩(FakeLee)", "가짜재미코딩"),
        ("가짜강사 김가짜 (모두의 AI 교육)", "가짜강사 김가짜"),
        # 밑줄 + 라틴 꼬리
        ("가짜대디_FakeDaddy", "가짜대디"),
        ("가짜윤 mountain_fake", "가짜윤"),
        # 쉼표는 손대지 않는다
        ("가짜 사업 전략, 가짜트리", "가짜 사업 전략, 가짜트리"),
        # 한글이 없으면 그대로
        ("FAKEkg", "FAKEkg"),
        ("FAKE AI LAB", "FAKE AI LAB"),
        # 끝 마침표 제거는 유지
        ("가짜오늘도밖입니다.", "가짜오늘도밖입니다"),
    ],
)
def test_script_display_name_keeps_korean_and_cuts_tails(title: str, expected: str) -> None:
    """낭독 이름: 한글 낱말은 보존하고, 라틴 꼬리 · 구분 뒤 · 끝 괄호는 뗀다."""
    assert display_name(title) == expected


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
    assert text == "4위는 가짜채널4입니다. 본문입니다. 추천 문장입니다."


def test_script_card_text_name_ending_with_imnida_reads_as_channel() -> None:
    """이름이 「…입니다」로 끝나면 「…입니다입니다」 대신 「○○ 채널입니다」로 읽는다."""
    import dataclasses

    ch = dataclasses.replace(_channel(5, IDS[0]), title="가짜는오늘도밖입니다")
    card = ScriptCard(channel_id=IDS[0], rank=5, features=[], body="본문입니다.", numbers="", recommend="추천.")
    assert card_text(card, ch).startswith("5위는 가짜는오늘도밖 채널입니다. ")


def test_script_card_text_has_no_subscriber_or_view_numbers() -> None:
    """D50: 낭독에는 구독자 · 조회수 숫자 문장을 넣지 않는다(화면 자료표로 옮김)."""
    ch = _channel(3, IDS[0], top=_video())
    card = ScriptCard(
        channel_id=IDS[0],
        rank=3,
        features=["가", "나", "다"],
        body="본문입니다.",
        numbers=numbers_sentence(ch),
        recommend="추천 문장입니다.",
    )
    text = card_text(card, ch)
    assert "구독자" not in text and "조회수" not in text and "회" not in text
    assert text.startswith("3위는 가짜채널3입니다.")


def test_script_criteria_table_is_ranked_10_to_1_with_fields() -> None:
    """선정 기준 자료표: 10위 → 1위, 자료 값 그대로(구독자 비공개는 None)."""
    chans = [_channel(1, IDS[0], subs=None, top=_video("가짜 최고 영상", 77)), _channel(2, IDS[1]), _channel(3, IDS[2])]
    written = {c: {"features": ["a", "b", "c"], "body": "x", "recommend": "y"} for c in IDS}
    script = assemble(_episode(chans), written)
    table = script.criteria_table
    assert [row["rank"] for row in table] == [3, 2, 1]
    first = table[-1]
    assert set(first) == {
        "rank", "name", "subscribers", "total_views_recent", "n_used", "total_views",
        "long_count", "short_count", "top_video_title", "top_video_views",
    }
    assert first["name"] == "가짜채널1"
    assert first["subscribers"] is None
    assert first["top_video_title"] == "가짜 최고 영상"
    assert first["top_video_views"] == 77
    assert first["total_views_recent"] == 22400


def test_script_outro_has_closing_sentence_before_comment_request() -> None:
    """끝 낭독: 자료표 안내 문장(숫자 낭독 없음)을 두고, 댓글 요청을 맨 마지막에 둔다."""
    text = outro_text(_episode([_channel(1, IDS[0])]))
    assert CLOSING_SENTENCE in text
    assert "화면의 표에 구독자" in CLOSING_SENTENCE
    assert text.index(CLOSING_SENTENCE) < text.index("댓글로 남겨 주세요.")
    assert text.endswith("댓글로 남겨 주세요.")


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
        # 자른 뒤 닫히지 않은 여는 괄호는 떼어 낸다
        ("가짜폰에서 반드시 끄고 써야하는 설정 8가지 (feat. 가짜폰12 프로)", "가짜폰에서 반드시 끄고 써야하는 설정 8가지"),
        # 길이 안이면 자르지 않으므로 완결된 괄호는 그대로 남는다
        ("설정 8가지 (꿀팁)", "설정 8가지 (꿀팁)"),
    ],
)
def test_script_spoken_title_cleans_tags_and_cuts_at_boundary(raw: str, expected: str) -> None:
    """낭독용 제목: [SUB] 같은 꼬리표 · 자음 · 그림 문자를 떼고, 길면 구절 경계에서 자른다."""
    from pipeline.script import spoken_title

    assert spoken_title(raw) == expected
