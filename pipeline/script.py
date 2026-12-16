"""대본 조립 — 숫자 문장 · 인트로 · 아웃트로 · 카드 조립 · 낭독 문장.

숫자 · 이름은 전부 코드가 자료에서 채운다. LLM 이 쓴 글(features · body · recommend)만 받는다.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Final

from pipeline.numfmt import spoken_count, spoken_day
from pipeline.schema import SCRIPT_SCHEMA, Episode, EpisodeChannel, Script, ScriptCard

TOP_TITLE_LEN: Final[int] = 40
_HANGUL_RE: Final[re.Pattern[str]] = re.compile(r"[가-힣]")
# 한글 뒤 공백 + 라틴 문자 꼬리(예: 「가짜산 FakeSan」)
_LATIN_TAIL_RE: Final[re.Pattern[str]] = re.compile(r"(?<=[가-힣\d])\s+[A-Za-z][\w .&'\-]*$")


def display_name(title: str) -> str:
    """채널 이름에서 영어 병기를 뗀다. 한글이 없으면 그대로 둔다.

    Args:
        title: 채널 제목.

    Returns:
        낭독에 쓸 이름.
    """
    # 끝의 마침표는 낭독 이름에서 뗀다(「…입니다.입니다」 방지)
    text = title.strip().rstrip(".")
    if not _HANGUL_RE.search(text):
        return text
    return _LATIN_TAIL_RE.sub("", text).strip()


_TAG_RE: Final[re.Pattern[str]] = re.compile(r"\[[^\]]{1,10}\]")
_CONSONANTS_RE: Final[re.Pattern[str]] = re.compile(r"[ㄱ-ㅎ]+")
_SEP_RE: Final[re.Pattern[str]] = re.compile(r"\s*[ㅣ|/]+\s*")
_SEGMENT_RE: Final[re.Pattern[str]] = re.compile(r"(?<=[.!?,])\s+")


def _join_sep(match: re.Match[str]) -> str:
    """구분 기호(ㅣ · | · /)를 낭독용 쉼표로. 앞이 문장 부호면 띄어쓰기만."""
    before = match.string[: match.start()].rstrip()
    return " " if before.endswith(("?", "!", ".")) else ", "


def spoken_title(title: str) -> str:
    """영상 제목을 낭독용으로 정리한다(화면에는 원래 제목을 쓴다).

    [SUB] 같은 꼬리표 · 그림 문자 · 「ㄷㄷ」 같은 자음을 떼고, ㅣ · / 구분은 쉼표로 바꾼다.
    TOP_TITLE_LEN 자를 넘으면 구절 경계에서, 경계가 없으면 낱말 경계에서 자른다.

    Args:
        title: 원래 영상 제목.

    Returns:
        낭독용 제목.
    """
    text = _TAG_RE.sub(" ", title)
    text = "".join(c for c in text if unicodedata.category(c) not in ("So", "Sk", "Mn", "Cf", "Cn"))
    text = _CONSONANTS_RE.sub(" ", text)
    text = _SEP_RE.sub(_join_sep, text)
    text = re.sub(r"\s+", " ", text).strip(" ,")
    if len(text) > TOP_TITLE_LEN:
        kept = ""
        for segment in _SEGMENT_RE.split(text):
            candidate = f"{kept} {segment}" if kept else segment
            if len(candidate) > TOP_TITLE_LEN:
                break
            kept = candidate
        if not kept:
            cut = text[:TOP_TITLE_LEN]
            kept = cut.rsplit(" ", 1)[0] if " " in cut else cut
        text = kept
    return text.rstrip(" ,.·")


def numbers_sentence(ch: EpisodeChannel) -> str:
    """채널 숫자 문장을 고정 틀로 만든다(숫자는 낭독용 표기).

    Args:
        ch: 순위에 든 채널 한 줄.

    Returns:
        구독자 · 평균 조회수 · 누적 · 편수 · 최고 영상 문장.
    """
    if ch.subscribers is None:
        head = "구독자 수는 비공개입니다. "
    else:
        head = f"구독자 {spoken_count(ch.subscribers)}명, "
    text = (
        f"{head}최근 일반 영상 {spoken_count(ch.n_used)}편 평균 조회수 "
        f"{spoken_count(ch.avg_views_recent)}회. "
        f"누적 조회수 {spoken_count(ch.total_views)}회, "
        f"일반 영상 {spoken_count(ch.long_count)}편과 쇼츠 {spoken_count(ch.short_count)}편을 올렸습니다."
    )
    if ch.top_video is not None:
        title = spoken_title(ch.top_video.title)
        text += (
            f" 최고 인기 영상은 「{title}」, {spoken_count(ch.top_video.views)}회입니다."
        )
    return text


def intro_text(ep: Episode) -> str:
    """편 인트로: 제목 · 기준일 · 집계 기준.

    Args:
        ep: 편 자료 묶음.

    Returns:
        인트로 낭독 문장.
    """
    metric = ep.criteria["metric"]
    exclude = ep.criteria["exclude"]
    return (
        f"{ep.title}. {spoken_day(ep.asof)} 현재, {metric}({exclude}) 기준으로 "
        "자체 집계한 순위입니다. 10위부터 만나 보시죠."
    )


def outro_text(ep: Episode) -> str:
    """편 아웃트로: 순위 기준 재고지 · 공식 순위가 아님 · 다음 편 주제 요청.

    Args:
        ep: 편 자료 묶음.

    Returns:
        아웃트로 낭독 문장.
    """
    metric = ep.criteria["metric"]
    exclude = ep.criteria["exclude"]
    return (
        f"순위 기준은 {metric}({exclude})입니다. "
        "YouTube 공식 순위가 아니라 공개 수치로 직접 집계한 결과입니다. "
        "다음 편에서 다뤘으면 하는 주제는 댓글로 남겨 주세요."
    )


def assemble(ep: Episode, written: dict[str, dict[str, Any]]) -> Script:
    """LLM 글과 코드 숫자를 합쳐 대본을 만든다. 카드는 10위 → 1위 순서.

    Args:
        ep: 편 자료 묶음.
        written: channel_id → {"features": [...], "body": str, "recommend": str}.

    Returns:
        대본(Script).

    Raises:
        ValueError: 글이 없는 채널이 있으면.
    """
    missing = [ch.channel_id for ch in ep.channels if ch.channel_id not in written]
    if missing:
        raise ValueError(f"글이 없는 채널: {', '.join(missing)}")
    cards: list[ScriptCard] = []
    for ch in sorted(ep.channels, key=lambda c: c.rank, reverse=True):
        entry = written[ch.channel_id]
        cards.append(
            ScriptCard(
                channel_id=ch.channel_id,
                rank=ch.rank,
                features=list(entry["features"]),
                body=str(entry["body"]),
                numbers=numbers_sentence(ch),
                recommend=str(entry["recommend"]),
            )
        )
    return Script(
        schema=SCRIPT_SCHEMA,
        episode_key=ep.key,
        asof=ep.asof,
        intro=intro_text(ep),
        cards=cards,
        outro=outro_text(ep),
    )


def card_text(card: ScriptCard, ch: EpisodeChannel) -> str:
    """카드 한 장의 낭독 전체.

    Args:
        card: 대본 카드.
        ch: 같은 채널의 자료 한 줄(이름용).

    Returns:
        「4위는 ○○입니다. 소개. 숫자. 추천」 꼴 문자열.
    """
    name = display_name(ch.title)
    return f"{card.rank}위는 {name}입니다. {card.body} {card.numbers} {card.recommend}"
