"""순수 안전 함수 테스트 — 한글 비율 · 한국 채널 판정 · 거르는 낱말. 가짜 자료만 쓴다."""

from __future__ import annotations

from pipeline.safety import hangul_ratio, has_unsafe_word, is_korean_channel


def test_safety_hangul_ratio_counts_only_letters() -> None:
    """공백 · 숫자 · 기호는 빼고 글자 중 한글 비율을 잰다."""
    assert hangul_ratio("abc 등산 123 !?") == 0.4


def test_safety_hangul_ratio_is_zero_without_letters() -> None:
    """글자가 하나도 없으면 0.0."""
    assert hangul_ratio("") == 0.0
    assert hangul_ratio("123 !? ...") == 0.0


def test_safety_korean_channel_by_country_code() -> None:
    """국가 코드가 KR 이면 제목이 영어여도 한국 채널이다."""
    assert is_korean_channel("Fake Hiking Vlog", "", "KR") is True


def test_safety_korean_channel_by_hangul_ratio_threshold() -> None:
    """국가 정보가 없어도 제목+소개의 한글 비율이 0.3 이상이면 한국 채널."""
    assert is_korean_channel("가짜 등산 채널", "", "") is True
    # 글자 10개 중 한글 3개 = 0.3 (경계 포함)
    assert is_korean_channel("가나다 abcdefg", "", "US") is True


def test_safety_not_korean_when_foreign_and_no_hangul() -> None:
    """국가가 KR 이 아니고 한글이 거의 없으면 한국 채널이 아니다."""
    assert is_korean_channel("Fake Hiking Vlog", "English description", "US") is False


def test_safety_unsafe_word_returns_first_hit_in_text_order() -> None:
    """거르는 낱말이 여럿이면 글에서 먼저 나온 낱말을 돌려준다."""
    assert has_unsafe_word("카지노 도박 사이트", ["도박", "카지노"]) == "카지노"


def test_safety_unsafe_word_none_when_clean() -> None:
    """걸리는 낱말이 없으면 None."""
    assert has_unsafe_word("여자 등산 브이로그", ["도박", "토토"]) is None
    assert has_unsafe_word("토토 사이트", []) is None
