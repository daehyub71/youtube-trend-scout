"""numfmt 테스트 — 낭독용 한국어 수 표기 · 날짜 · 경과 일수. 가짜 값만 쓴다."""

from __future__ import annotations

import pytest

from pipeline.numfmt import ago_days, spoken_count, spoken_date


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (845, "845"),
        (8850, "8천850"),
        (22400, "2만 2천4백"),
        (23300, "2만 3천3백"),
        (41274, "4만 1천3백"),
        (838699, "83만 9천"),
        (3490000, "349만"),
        (45470000, "4,547만"),
        (120000000, "1억 2천만"),
        (139840000, "1억 4천만"),
        (205000000, "2억 5백만"),
        (0, "0"),
    ],
)
def test_numfmt_spoken_count_table(value: int, expected: str) -> None:
    """낭독용 수 표기 표 — 유효 숫자 3자리 반올림(1000만 이상은 만 단위)."""
    assert spoken_count(value) == expected


def test_numfmt_spoken_count_rejects_negative() -> None:
    """음수는 받지 않는다."""
    with pytest.raises(ValueError):
        spoken_count(-1)


def test_numfmt_spoken_date_is_korean_year_month() -> None:
    """ISO 날짜를 「2017년 6월」로 쓴다."""
    assert spoken_date("2017-06-03T10:00:00Z") == "2017년 6월"


def test_numfmt_ago_days_counts_whole_days() -> None:
    """두 시각 사이의 경과 일수(내림)."""
    assert ago_days("2026-12-01T00:00:00Z", "2026-12-15T12:00:00Z") == 14


def test_numfmt_ago_days_zero_for_same_day() -> None:
    """같은 날이면 0."""
    assert ago_days("2026-12-15T00:00:00+00:00", "2026-12-15T23:00:00+00:00") == 0
