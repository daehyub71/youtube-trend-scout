"""화면 문자열 해석 — 한국어 숫자 표기와 연락처 지우기."""

from __future__ import annotations

import re

_COUNT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(억|천만|만|천|[KkMmBb](?![A-Za-z]))?")
_UNIT_MULT = {
    "억": 100_000_000,
    "천만": 10_000_000,
    "만": 10_000,
    "천": 1_000,
    "k": 1_000,
    "m": 1_000_000,
    "b": 1_000_000_000,
}
# 경과 시간 표현(「3일 전」 「13시간 전」)은 조회수가 아니다
_TIME_RE = re.compile(r"\d\s*(?:일|시간|분|초|주|개월|달|년)\s*전")

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_EMAIL_SPOKEN_RE = re.compile(
    r"[A-Za-z0-9._%+-]+\s*(?:\(at\)|\[at\]|\s+at\s+)\s*[A-Za-z0-9-]+"
    r"(?:\s*(?:\(dot\)|\[dot\]|\s+dot\s+|\.)\s*[A-Za-z0-9-]+)*"
    r"\s*(?:\(dot\)|\[dot\]|\s+dot\s+|\.)\s*[A-Za-z]{2,}",
    re.IGNORECASE,
)
# 국제 번호(+82·82), 국내 0 으로 시작하는 번호(010·02·031), 1588 류 대표번호
_PHONE_RES = (
    re.compile(r"(?<!\d)\+?82[-.\s]?\d{1,2}[-.\s]?\d{3,4}[-.\s]?\d{4}(?!\d)"),
    re.compile(r"(?<!\d)0\d{1,2}[-.\s)]*\d{3,4}[-.\s]*\d{4}(?!\d)"),
    re.compile(r"(?<!\d)1[568]\d{2}[-.\s]?\d{4}(?!\d)"),
)
# 계좌번호: 숫자 묶음이 하이픈 · 공백 하나로 이어진 것. 앞뒤가 숫자 · 쉼표 · 점이면 제외
_ACCOUNT_RE = re.compile(r"(?<![\d,.])\d+(?:[- ]\d+)*(?![\d,.])")
_ACCOUNT_MIN_DIGITS = 10
_ACCOUNT_MAX_DIGITS = 16
CONTACT_MASK = "[연락처 삭제]"


def parse_count(text: str) -> int | None:
    """화면 숫자 표기를 정수로 바꾼다.

    단위가 있는 값(K·M·B · 억 · 만 · 천)은 단위 붙은 것만 더한다(「1만 2천」 = 12000).
    단위가 없으면 첫 숫자. 경과 시간 표현은 None.

    Args:
        text: "3.2만", "1.2K", "1억 2천만", "구독자 3명" 같은 문자열.

    Returns:
        해석한 정수. 숫자가 없거나 경과 시간이면 None.
    """
    cleaned = text.replace(",", "")
    matches = _COUNT_RE.findall(cleaned)
    unit_hits = [(num, unit) for num, unit in matches if unit]
    if unit_hits:
        return round(sum(float(num) * _UNIT_MULT[unit.lower()] for num, unit in unit_hits))
    if not matches:
        return None
    if _TIME_RE.search(cleaned):
        return None
    return round(float(matches[0][0]))


def _mask_account(match: re.Match[str]) -> str:
    """10~16자리 숫자 묶음이면 자리표시로, 아니면 원문 그대로."""
    digits = sum(ch.isdigit() for ch in match.group(0))
    if _ACCOUNT_MIN_DIGITS <= digits <= _ACCOUNT_MAX_DIGITS:
        return CONTACT_MASK
    return match.group(0)


def strip_contacts(text: str) -> str:
    """이메일 · 전화번호(여러 표기) · 계좌번호를 연락처 자리표시로 바꾼다.

    Args:
        text: 소개 글 등 원문.

    Returns:
        연락처가 자리표시로 바뀐 문자열.
    """
    out = _EMAIL_RE.sub(CONTACT_MASK, text)
    out = _EMAIL_SPOKEN_RE.sub(CONTACT_MASK, out)
    for pattern in _PHONE_RES:
        out = pattern.sub(CONTACT_MASK, out)
    out = _ACCOUNT_RE.sub(_mask_account, out)
    return out
