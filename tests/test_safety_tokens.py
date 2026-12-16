"""거르는 낱말 토큰 일치 테스트 (I). 부분 문자열이 아니라 토큰 단위다. 가짜 자료만 쓴다."""

from __future__ import annotations

from pipeline.safety import has_unsafe_word


def test_tokens_exact_and_particle_attached() -> None:
    """낱말과 같거나, 뒤에 조사만 붙은 토큰은 걸린다."""
    assert has_unsafe_word("토토 사이트", ["토토"]) == "토토"
    assert has_unsafe_word("도박은 안 돼", ["도박"]) == "도박"
    assert has_unsafe_word("카지노로 가자", ["카지노"]) == "카지노"


def test_tokens_no_substring_match() -> None:
    """성인봉 · 토토로 처럼 낱말이 다른 말의 일부면 걸리지 않는다."""
    assert has_unsafe_word("성인봉 등산", ["성인"]) is None
    assert has_unsafe_word("토토로 영화", ["토토"]) is None
