"""YouTube Data API 쿼터 예산 (NFR-4).

일 10,000유닛을 넘기면 다음 날까지 수집이 막힌다. 그래서 "쓰고 나서 확인"이 아니라
"호출 전에 확인하고, 안 되면 그 호출을 건너뛴다"가 규약이다.
"""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

if TYPE_CHECKING:
    from pipeline.store import Store

# 유튜브 쿼터는 태평양 시간 자정에 초기화된다.
PACIFIC = ZoneInfo("America/Los_Angeles")

# channels · playlistItems · videos 호출은 1유닛
COST_LIST = 1
# search.list 는 100유닛
COST_SEARCH = 100


class QuotaExceeded(RuntimeError):
    """예산을 넘기는 지출을 시도한 경우."""


class QuotaBudget:
    """하루치 쿼터 예산.

    하루 안에 여러 번 실행될 수 있으므로 used 를 이어서 쓴다.
    """

    def __init__(self, daily_limit: int = 10000, used: int = 0) -> None:
        """예산을 만든다.

        Args:
            daily_limit: 하루 한도 유닛.
            used: 이미 사용한 유닛.
        """
        self.daily_limit = daily_limit
        self.used = used

    @property
    def remaining(self) -> int:
        """남은 유닛."""
        return max(0, self.daily_limit - self.used)

    def can_afford(self, cost: int) -> bool:
        """이 비용을 지출할 여유가 있는지 확인한다.

        Args:
            cost: 지출하려는 유닛.

        Returns:
            지출 가능하면 True.
        """
        return cost <= self.remaining

    def spend(self, cost: int) -> None:
        """유닛을 사용 처리한다. 한도를 넘기면 쓰지 않고 예외를 낸다.

        Args:
            cost: 사용할 유닛.

        Raises:
            QuotaExceeded: 한도를 넘기는 경우.
        """
        if not self.can_afford(cost):
            raise QuotaExceeded(
                f"쿼터 초과: {self.used} + {cost} > {self.daily_limit}. 이번 주기 수집을 중단합니다."
            )
        self.used += cost


def quota_day(now: dt.datetime) -> str:
    """쿼터 날짜(태평양 시간 기준 YYYY-MM-DD)를 돌려준다.

    Args:
        now: 시각대가 있는 현재 시각.

    Returns:
        태평양 시간 날짜 문자열.

    Raises:
        ValueError: 시각대가 없는 값일 때.
    """
    if now.tzinfo is None:
        raise ValueError("시각대가 있는 시각만 받는다")
    return now.astimezone(PACIFIC).strftime("%Y-%m-%d")


def load_budget(store: Store, now: dt.datetime) -> QuotaBudget:
    """저장소에 기록된 오늘(태평양 날짜) 사용량으로 예산을 만든다.

    Args:
        store: 저장소.
        now: 현재 시각.

    Returns:
        이미 쓴 만큼 채운 예산.
    """
    raw = store.get_meta(f"quota:{quota_day(now)}")
    return QuotaBudget(used=int(raw) if raw else 0)


def save_budget(store: Store, budget: QuotaBudget, now: dt.datetime) -> None:
    """오늘(태평양 날짜) 사용량을 저장소에 기록한다.

    Args:
        store: 저장소.
        budget: 사용량을 담은 예산.
        now: 현재 시각.
    """
    store.set_meta(f"quota:{quota_day(now)}", str(budget.used))
