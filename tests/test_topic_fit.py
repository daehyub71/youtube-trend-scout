"""topic_fit 순수 함수 테스트 — 제목 중 키워드가 든 비율. 가짜 자료만 쓴다."""

from __future__ import annotations

from pipeline.metrics import topic_fit


def test_topic_fit_is_share_of_titles_with_any_keyword() -> None:
    """키워드가 하나라도 든 제목의 비율을 소수 2자리로 돌려준다."""
    assert topic_fit(["등산 브이로그", "요리"], ["등산"]) == 0.5
    assert topic_fit(["비박 여행", "야영장", "카페"], ["야영", "비박"]) == 0.67


def test_topic_fit_ignores_case() -> None:
    """대소문자를 무시한다."""
    assert topic_fit(["HIKING vlog", "cooking"], ["hiking"]) == 0.5


def test_topic_fit_zero_without_titles() -> None:
    """제목이 없으면 0.0."""
    assert topic_fit([], ["등산"]) == 0.0
