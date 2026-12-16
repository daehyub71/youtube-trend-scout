"""QuotaBudget 테스트 (T1-4). 한도 경계와 넘을 때 지출이 안 써지는지 확인한다."""

from __future__ import annotations

import pytest

from pipeline.api.quota import COST_LIST, COST_SEARCH, QuotaBudget, QuotaExceeded


def test_quota_default_limit_is_10000() -> None:
    """기본 한도는 일 10,000유닛이다."""
    assert QuotaBudget().remaining == 10_000


def test_quota_remaining_subtracts_used() -> None:
    """남은 유닛은 한도에서 사용분을 뺀 값이다."""
    assert QuotaBudget(daily_limit=100, used=30).remaining == 70


def test_quota_can_afford_at_exact_limit() -> None:
    """남은 유닛과 같은 비용은 지출할 수 있다."""
    assert QuotaBudget(daily_limit=100, used=0).can_afford(100) is True


def test_quota_can_afford_false_over_limit() -> None:
    """남은 유닛을 넘는 비용은 지출할 수 없다."""
    assert QuotaBudget(daily_limit=100, used=1).can_afford(100) is False


def test_quota_spend_to_exact_limit_allowed() -> None:
    """한도에 정확히 맞춰 쓰는 것은 허용된다."""
    budget = QuotaBudget(daily_limit=100)
    budget.spend(60)
    budget.spend(40)
    assert budget.remaining == 0
    assert budget.used == 100


def test_quota_spend_over_limit_raises_and_keeps_used() -> None:
    """넘는 지출은 QuotaExceeded 를 내고 사용량을 바꾸지 않는다."""
    budget = QuotaBudget(daily_limit=100, used=95)
    with pytest.raises(QuotaExceeded):
        budget.spend(COST_SEARCH)
    assert budget.used == 95


def test_quota_exceeded_is_runtime_error() -> None:
    """QuotaExceeded 는 RuntimeError 하위 클래스다."""
    assert issubclass(QuotaExceeded, RuntimeError)


def test_quota_cost_constants() -> None:
    """유닛 상수: list 는 1, search 는 100."""
    assert COST_LIST == 1
    assert COST_SEARCH == 100
