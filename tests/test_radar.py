"""radar 테스트 — 흐름 비율 · 순위 점수 · 주제 점수 · 보고서. 가짜 자료만 쓴다."""

from __future__ import annotations

from urllib.parse import quote

import pytest

from pipeline import radar as rd


def test_radar_window_ratio_compares_recent_to_prior() -> None:
    """마지막 recent 개 평균을 그 앞 prior 개 평균으로 나눈다."""
    series = [1.0] * 8 + [2.0] * 4
    assert rd.window_ratio(series, 4, 8) == pytest.approx(2.0)


def test_radar_window_ratio_none_when_short_or_zero() -> None:
    """길이가 모자라거나 앞 평균이 0 이면 None."""
    assert rd.window_ratio([1.0, 2.0], 4, 8) is None
    assert rd.window_ratio([0.0] * 8 + [1.0] * 4, 4, 8) is None


def test_radar_yoy_ratio_uses_same_weeks_last_year() -> None:
    """마지막 4주 평균을 52주 앞의 같은 4주 평균과 비교한다."""
    series = [1.0] * 4 + [5.0] * 48 + [3.0] * 4
    assert rd.yoy_ratio(series) == pytest.approx(3.0)


def test_radar_yoy_ratio_none_when_short() -> None:
    """56주보다 짧으면 None."""
    assert rd.yoy_ratio([1.0] * 55) is None


def test_radar_level_ratio_is_topic_over_anchor() -> None:
    """주제 마지막 4주 평균 ÷ 기준 주제 마지막 4주 평균."""
    assert rd.level_ratio([2.0] * 4, [4.0] * 4) == pytest.approx(0.5)
    assert rd.level_ratio([2.0] * 4, [0.0] * 4) is None
    assert rd.level_ratio([2.0] * 3, [4.0] * 4) is None


def test_radar_rank01_orders_and_skips_none() -> None:
    """None 은 빼고 오름차순 순위를 0~1 로 바꾼다."""
    out = rd.rank01({"a": 1.0, "b": 3.0, "c": None})
    assert out == {"a": 0.0, "b": 1.0}


def test_radar_rank01_single_value_is_one() -> None:
    """값이 하나면 1.0."""
    assert rd.rank01({"a": 5.0}) == {"a": 1.0}


def test_radar_rank01_ties_share_average_rank() -> None:
    """같은 값은 평균 순위를 받는다."""
    out = rd.rank01({"a": 1.0, "b": 1.0, "c": 2.0})
    assert out["a"] == pytest.approx(0.25)
    assert out["b"] == pytest.approx(0.25)
    assert out["c"] == pytest.approx(1.0)


def test_radar_google_momentum_falls_back_to_prev_period() -> None:
    """series 가 비면 전기간 변화율(%)로 1 + pct/100."""
    assert rd.google_momentum_from([], 20) == pytest.approx(1.2)
    assert rd.google_momentum_from([], None) is None
    assert rd.google_momentum_from([1.0] * 90, None) == pytest.approx(1.0)


def _signal(key: str, value: float, supply: int | None) -> rd.TopicSignals:
    """성분 값이 모두 같은 가짜 주제 신호를 만든다."""
    return rd.TopicSignals(
        key=key,
        label=key,
        naver_momentum=value,
        naver_yoy=value,
        naver_level=value,
        google_momentum=value,
        supply=supply,
        rising_queries=[],
        rising_topics=[],
        episodes=[],
        result_views=None,
    )


WEIGHTS = {"naver_momentum": 25, "naver_yoy": 25, "google_momentum": 20, "naver_level": 10,
           "supply": 20}


def test_radar_score_topics_best_gets_full_score_and_sorts() -> None:
    """모든 성분에서 1위면 100점, 꼴찌는 0점. 점수 내림차순."""
    rows = rd.score_topics([_signal("low", 1.0, 5), _signal("high", 9.0, 50)], WEIGHTS, 15)
    assert [r["key"] for r in rows] == ["high", "low"]
    assert rows[0]["score"] == pytest.approx(100.0)
    assert rows[1]["score"] == pytest.approx(0.0)


def test_radar_score_topics_flags_missing_and_thin_supply() -> None:
    """공급 없음은 「미측정」, 후보가 기준보다 적으면 「후보 부족」, 나머지 None 성분은 「없음」."""
    unmeasured = _signal("a", 1.0, None)
    thin = _signal("b", 2.0, 3)
    missing = rd.TopicSignals(
        key="c", label="c", naver_momentum=None, naver_yoy=2.0, naver_level=2.0,
        google_momentum=2.0, supply=40, rising_queries=[], rising_topics=[],
        episodes=["hiking-longform"], result_views=1234,
    )
    rows = {r["key"]: r for r in rd.score_topics([unmeasured, thin, missing], WEIGHTS, 15)}
    assert "미측정" in rows["a"]["flags"]
    assert "후보 부족" in rows["b"]["flags"]
    assert any("없음" in f for f in rows["c"]["flags"])
    assert rows["c"]["episodes"] == ["hiking-longform"]
    assert rows["c"]["result_views"] == 1234
    assert rows["c"]["components"]["naver_momentum"]["value"] is None


def test_radar_render_markdown_has_table_links_and_rising_queries() -> None:
    """보고서에 표, 주제별 급상승 검색어(급등 · +N%), 구글 트렌드 주소가 들어간다."""
    row = {
        "rank": 1,
        "key": "hiking",
        "label": "등산",
        "score": 88.0,
        "components": {
            "naver_momentum": {"value": 1.12, "rank01": 1.0},
            "naver_yoy": {"value": 1.3, "rank01": 1.0},
            "google_momentum": {"value": None, "rank01": None},
            "naver_level": {"value": 1.0, "rank01": 1.0},
            "supply": {"value": 22, "rank01": 1.0},
        },
        "flags": [],
        "episodes": ["hiking-longform"],
        "result_views": None,
        "rising_queries": [
            {"text": "등산 가방", "change_pct": None, "breakout": True},
            {"text": "등산화 세척", "change_pct": 250, "breakout": False},
        ],
        "rising_topics": [],
        "google_term": "등산",
    }
    md = rd.render_markdown([row], {"asof": "2026-12-16T06:30:00Z"})
    assert "| 1 |" in md
    assert "×1.12" in md
    assert "등산 가방 · 급등" in md
    assert "+250%" in md
    assert "상대 지수" in md
    assert "https://trends.google.co.kr/trends/explore?date=today%203-m&geo=KR&gprop=youtube&hl=ko&q=" + quote("등산") in md


def test_radar_score_topics_google_breakout_flag_replaces_missing_flag() -> None:
    """구글 「급등」 주제는 흐름 값이 None 이고 「구글 급등(검색량 적음)」 표시를 받는다."""
    base = _signal("hot", 2.0, 40)
    hot = rd.TopicSignals(
        key="hot", label="hot", naver_momentum=2.0, naver_yoy=2.0, naver_level=2.0,
        google_momentum=None, supply=40, rising_queries=[], rising_topics=[],
        episodes=[], result_views=None, google_breakout=True,
    )
    rows = {r["key"]: r for r in rd.score_topics([base, hot], WEIGHTS, 15)}
    assert "구글 급등(검색량 적음)" in rows["hot"]["flags"]
    assert not any("구글 흐름" in f and "없음" in f for f in rows["hot"]["flags"])
    assert rows["hot"]["components"]["google_momentum"]["value"] is None
