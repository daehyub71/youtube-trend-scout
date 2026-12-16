"""textnum 테스트 — 화면 숫자 표기 해석과 연락처 지우기."""

from __future__ import annotations

import pytest

from pipeline.ego.textnum import parse_count, strip_contacts


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("3.2만", 32000),
        ("4.3천", 4300),
        ("1.2억", 120000000),
        ("845", 845),
        ("구독자 2.33만명", 23300),
        ("조회수 69,619,760회", 69619760),
        ("동영상 210개", 210),
        ("구독자 3명", 3),
    ],
)
def test_textnum_parse_count_korean_notation(text: str, expected: int) -> None:
    """한국어 화면 숫자(만·천·억, 쉼표)를 정수로 바꾼다."""
    assert parse_count(text) == expected


def test_textnum_parse_count_returns_none_without_digits() -> None:
    """숫자가 없으면 None."""
    assert parse_count("구독자 없음") is None
    assert parse_count("") is None


def test_textnum_strip_contacts_removes_email() -> None:
    """이메일 주소는 연락처 자리표시로 바뀐다."""
    text = "문의는 sample.user@example.com 으로 주세요."
    assert strip_contacts(text) == "문의는 [연락처 삭제] 으로 주세요."


@pytest.mark.parametrize(
    "phone",
    ["010-1234-5678", "010 1234 5678", "+82 10-1234-5678"],
)
def test_textnum_strip_contacts_removes_phone(phone: str) -> None:
    """전화번호 세 가지 표기를 모두 지운다."""
    assert strip_contacts(f"연락 {phone} 바랍니다") == "연락 [연락처 삭제] 바랍니다"


def test_textnum_strip_contacts_keeps_plain_text() -> None:
    """연락처가 없는 글은 그대로 둔다."""
    text = "매주 일요일 업로드 2017년부터"
    assert strip_contacts(text) == text
