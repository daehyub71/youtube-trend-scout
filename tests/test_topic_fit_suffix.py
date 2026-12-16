"""topic_fit 접미 낱말 테스트 (E) — 한 글자 키워드의 부분 문자열 오인 방지. 가짜 자료만 쓴다."""

from __future__ import annotations

from pipeline.metrics import topic_fit


def test_suffix_matches_token_that_ends_with_word() -> None:
    """길이 3 이상 토큰이 접미 낱말로 끝나면 일치한다."""
    assert topic_fit(["설악산 케이블카"], [], ["산"]) == 1.0
    assert topic_fit(["대청봉 정상 오르기"], [], ["봉"]) == 1.0


def test_suffix_rejects_short_tokens_and_inner_matches() -> None:
    """부산 · 재산 같은 짧은 토큰, 산책 같이 중간에 든 경우는 일치하지 않는다."""
    assert topic_fit(["부산 여행", "재산 이야기", "산책 vlog"], [], ["산"], ["부산", "재산"]) == 0.0


def test_suffix_combines_with_keywords() -> None:
    """키워드와 접미 낱말 중 하나라도 맞으면 그 제목은 적합이다."""
    assert topic_fit(["설악산 케이블카", "부산 여행"], ["등산"], ["산"], ["부산"]) == 0.5
    assert topic_fit(["요리"], ["등산"], ["산"]) == 0.0
