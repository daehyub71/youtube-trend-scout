"""채널 안전 판정 순수 함수 — 한국 채널 여부 · 거르는 낱말 (네트워크 없음)."""

from __future__ import annotations

import re

_HANGUL_RANGES = (("가", "힣"), ("ㄱ", "ㆎ"))


def _is_hangul(ch: str) -> bool:
    """완성형 한글 또는 자모인지 본다."""
    return any(lo <= ch <= hi for lo, hi in _HANGUL_RANGES)


def hangul_ratio(text: str) -> float:
    """글자(공백 · 숫자 · 기호 제외) 중 한글 비율을 돌려준다.

    Args:
        text: 검사할 문자열.

    Returns:
        한글 글자 수 ÷ 전체 글자 수. 글자가 없으면 0.0.
    """
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return 0.0
    return sum(1 for ch in letters if _is_hangul(ch)) / len(letters)


def is_korean_channel(title: str, description: str, country: str) -> bool:
    """국가 코드가 KR 이거나 제목+소개의 한글 비율이 0.3 이상이면 한국 채널로 본다.

    Args:
        title: 채널 이름.
        description: 채널 소개 글.
        country: 채널 국가 코드(없으면 "").

    Returns:
        한국 채널이면 True.
    """
    if country == "KR":
        return True
    return hangul_ratio(f"{title} {description}") >= 0.3


_PARTICLES = ("은", "는", "이", "가", "을", "를", "의", "에", "도", "만", "과", "와", "으로", "로")
_TOKEN_RE = re.compile(r"[0-9A-Za-z가-힣]+")


def _attached(token: str, word: str) -> bool:
    """토큰이 낱말과 같거나, 낱말 뒤에 조사만 붙었는지 본다.

    「로」는 2글자 낱말 뒤에서는 붙은 것으로 보지 않는다(토토로 · 토토로 같은 고유명사).
    """
    if token == word:
        return True
    if not token.startswith(word):
        return False
    rest = token[len(word) :]
    if rest not in _PARTICLES:
        return False
    return not (rest == "로" and len(word) < 3)


def has_unsafe_word(text: str, words: list[str]) -> str | None:
    """text 에서 토큰 단위로 처음 걸리는 거르는 낱말을 돌려준다.

    부분 문자열이 아니라 토큰이 낱말과 같거나 낱말 + 조사인 경우만 걸린다.

    Args:
        text: 제목 · 소개 글.
        words: 거르는 낱말 목록.

    Returns:
        처음 걸린 낱말(목록에 적힌 그대로), 없으면 None.
    """
    for token in _TOKEN_RE.findall(text):
        low = token.lower()
        for word in words:
            w = word.lower()
            if w and _attached(low, w):
                return word
    return None
