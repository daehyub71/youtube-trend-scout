"""textnum 보강 테스트 (H · J). 가짜 자료만 쓴다."""

from __future__ import annotations

import pytest

from pipeline.ego.textnum import parse_count, strip_contacts


@pytest.mark.parametrize(
    ("text", "expected"),
    [("1.2K", 1200), ("3.4M", 3400000), ("1.2B", 1200000000), ("1억 2천만", 120000000), ("1만 2천", 12000)],
)
def test_textnum_parse_count_latin_and_mixed_units(text: str, expected: int) -> None:
    """K · M · B 와 억·만·천 이 섞인 표기를 정수로 바꾼다."""
    assert parse_count(text) == expected


@pytest.mark.parametrize("text", ["3일 전", "13시간 전", "2개월 전"])
def test_textnum_parse_count_time_expressions_are_none(text: str) -> None:
    """업로드 경과 시간 표현은 조회수가 아니므로 None."""
    assert parse_count(text) is None


@pytest.mark.parametrize(
    "contact",
    ["010.1234.5678", "02)123-4567", "1588-1234", "+821012345678", "010 - 1234 - 5678",
     "82-10-1234-5678", "hong at gmail.com", "hong(at)gmail.com"],
)
def test_textnum_strip_contacts_more_forms(contact: str) -> None:
    """점 · 괄호 · 국제 번호 · 대표번호 · 영문 표기 연락처도 지운다."""
    assert strip_contacts(f"연락 {contact} 바랍니다") == "연락 [연락처 삭제] 바랍니다"


def test_textnum_strip_contacts_keeps_year_ranges() -> None:
    """1990-2000 같은 연도 범위는 대표번호로 보지 않는다."""
    assert strip_contacts("1990-2000 활동") == "1990-2000 활동"


@pytest.mark.parametrize(
    "account",
    ["75730200065835", "123-456-789012", "1002 123 456789", "1002-1234-5678-9012"],
)
def test_textnum_strip_contacts_removes_account_number(account: str) -> None:
    """10~16자리 계좌번호(하이픈 · 공백 표기 포함)를 지운다."""
    assert strip_contacts(f"후원 : {account} 국민은행") == "후원 : [연락처 삭제] 국민은행"


@pytest.mark.parametrize(
    "text",
    ["2015.03.01 개설", "조회수 1,234,567회", "2015 03 01 업로드", "구독자 1234 명", "1234-5678 구간"],
)
def test_textnum_strip_contacts_keeps_dates_counts_and_short_numbers(text: str) -> None:
    """연도 · 날짜 · 4자리 이하 숫자 · 조회수 표기는 건드리지 않는다."""
    assert strip_contacts(text) == text
