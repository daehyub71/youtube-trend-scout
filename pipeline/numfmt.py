"""낭독 · 화면 공용 한국어 수 표기 · 날짜 · 경과 일수.

수 표기 규칙: 1000만 미만과 1억 이상은 유효 숫자 3자리로, 1000만~1억은 만 단위로 반올림한다.
예: 22400 → 「2만 2천4백」, 45470000 → 「4,547만」, 139840000 → 「1억 4천만」.
"""

from __future__ import annotations

from datetime import UTC, datetime

_MAN: int = 10_000
_EOK: int = 100_000_000
_SIG_LIMIT: int = 10_000_000  # 이 미만은 유효 숫자 3자리, 이상은 만 단위


def _pow10(exp: int) -> int:
    """10 의 거듭제곱(정수)."""
    return int(10**exp)


def _round_sig(n: int, digits: int = 3) -> int:
    """유효 숫자 `digits` 자리로 반올림한다(반올림 기준은 반올림 절반 올림)."""
    if n == 0:
        return 0
    exp = len(str(n)) - digits
    if exp <= 0:
        return n
    unit = _pow10(exp)
    return ((n + unit // 2) // unit) * unit


def _chunk(x: int) -> str:
    """0 < x < 10000 을 「8천850」 · 「4백」 · 「845」 꼴로 쓴다."""
    thousands, rest = divmod(x, 1000)
    text = f"{thousands}천" if thousands else ""
    if rest:
        if rest % 100 == 0:
            text += f"{rest // 100}백"
        else:
            text += str(rest)
    return text


def spoken_count(n: int) -> str:
    """정수를 낭독용 한국어 수 표기로 바꾼다.

    Args:
        n: 0 이상의 정수.

    Returns:
        「2만 2천4백」처럼 만 · 억 단위를 쓴 문자열.

    Raises:
        ValueError: n 이 음수이면.
    """
    if n < 0:
        raise ValueError("음수는 표기하지 않는다")
    if n < _SIG_LIMIT or n >= _EOK:
        value = _round_sig(n)
    else:
        value = ((n + _MAN // 2) // _MAN) * _MAN
    if value < _MAN:
        return _chunk(value) if value else "0"
    eok, rest_eok = divmod(value, _EOK)
    man, rest = divmod(rest_eok, _MAN)
    parts: list[str] = []
    if eok:
        parts.append(f"{eok}억")
    if man:
        if eok:
            parts.append(_chunk(man) + "만")
        else:
            parts.append(f"{man:,}만")
    if rest:
        parts.append(_chunk(rest))
    return " ".join(parts)


def _parse(iso: str) -> datetime:
    """ISO 8601 을 읽는다. 시간대가 없으면 UTC 로 본다."""
    text = iso.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def spoken_date(iso: str) -> str:
    """ISO 날짜를 「2017년 6월」 꼴로 쓴다.

    Args:
        iso: ISO 8601 날짜 또는 날짜시각.

    Returns:
        연 · 월만 담은 한국어 날짜.
    """
    moment = _parse(iso)
    return f"{moment.year}년 {moment.month}월"


def spoken_day(iso: str) -> str:
    """ISO 날짜를 「2026년 12월 15일」 꼴로 쓴다.

    Args:
        iso: ISO 8601 날짜 또는 날짜시각.

    Returns:
        연 · 월 · 일을 담은 한국어 날짜.
    """
    moment = _parse(iso)
    return f"{moment.year}년 {moment.month}월 {moment.day}일"


def ago_days(iso: str, now_iso: str) -> int:
    """`now_iso` 시각에서 `iso` 시각까지 지난 날 수(내림).

    Args:
        iso: 과거 시각.
        now_iso: 기준 시각.

    Returns:
        지난 일수(정수).
    """
    delta = _parse(now_iso) - _parse(iso)
    return delta.days
