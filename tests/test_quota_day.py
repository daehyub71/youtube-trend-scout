"""쿼터 날짜 · 누적 저장 테스트 (C). 태평양 시간 자정 기준. 가짜 자료만 쓴다."""

from __future__ import annotations

import datetime as dt
import pathlib

import pytest

from pipeline.api.quota import load_budget, quota_day, save_budget
from pipeline.store import Store


def test_quota_day_uses_pacific_midnight() -> None:
    """UTC 07:30 은 태평양 전날 23:30 이므로 전날 쿼터에 든다."""
    assert quota_day(dt.datetime(2026, 12, 15, 10, 0, tzinfo=dt.UTC)) == "2026-12-15"
    assert quota_day(dt.datetime(2026, 12, 15, 7, 30, tzinfo=dt.UTC)) == "2026-12-14"


def test_quota_day_rejects_naive_datetime() -> None:
    """시각대가 없는 값은 받지 않는다."""
    with pytest.raises(ValueError):
        quota_day(dt.datetime(2026, 12, 15, 10, 0))


def test_quota_budget_saved_and_loaded_per_pacific_day(tmp_path: pathlib.Path) -> None:
    """같은 태평양 날짜 안에서는 누적 사용량이 이어지고, 날짜가 바뀌면 0부터다."""
    morning = dt.datetime(2026, 12, 15, 10, 0, tzinfo=dt.UTC)
    next_day = dt.datetime(2026, 12, 16, 10, 0, tzinfo=dt.UTC)
    with Store(tmp_path / "q.sqlite") as store:
        first = load_budget(store, morning)
        assert first.used == 0
        first.spend(120)
        save_budget(store, first, morning)
        again = load_budget(store, dt.datetime(2026, 12, 15, 20, 0, tzinfo=dt.UTC))
        assert again.used == 120
        assert load_budget(store, next_day).used == 0
