"""naver_trend 테스트 — 기간 계산 · 묶음 · 응답 정리. 실제 네트워크를 부르지 않는다(가짜 opener)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from datetime import date, timedelta
from typing import Any

import pytest

from pipeline import naver_trend as nt


def test_naver_week_window_excludes_unfinished_week() -> None:
    """끝은 오늘 직전의 일요일이고, 시작은 그보다 weeks주 앞선 월요일이다."""
    today = date(2026, 12, 16)
    start, end = nt.week_window(today, 56)
    end_d = date.fromisoformat(end)
    assert end_d.weekday() == 6
    assert 0 < (today - end_d).days <= 7
    start_d = date.fromisoformat(start)
    assert start_d.weekday() == 0
    assert end_d - start_d == timedelta(days=56 * 7 - 1)


def test_naver_week_window_on_sunday_skips_today() -> None:
    """오늘이 일요일이어도 그 주는 덜 끝난 것으로 보고 한 주 앞 일요일을 끝으로 잡는다."""
    sunday = date(2026, 12, 13)
    assert sunday.weekday() == 6
    _, end = nt.week_window(sunday, 4)
    assert end == "2026-12-06"


def test_naver_make_batches_puts_anchor_in_every_batch() -> None:
    """기준 주제를 뺀 주제를 4개씩 묶고 모든 묶음에 기준 주제를 넣는다."""
    topics = {"hiking": ["등산"]}
    for i in range(9):
        topics[f"t{i}"] = [f"검색어{i}"]
    batches = nt.make_batches(topics, "hiking")
    assert len(batches) == 3
    seen: list[str] = []
    for batch in batches:
        assert "hiking" in batch
        assert len(batch) <= 5
        seen.extend(k for k in batch if k != "hiking")
    assert sorted(seen) == sorted(f"t{i}" for i in range(9))


def test_naver_make_batches_rejects_missing_anchor() -> None:
    """기준 주제가 없으면 오류를 낸다."""
    with pytest.raises(ValueError):
        nt.make_batches({"camping": ["캠핑"]}, "hiking")


def test_naver_series_by_topic_keeps_period_order() -> None:
    """응답의 title 별로 ratio 값을 period 순서 그대로 모은다."""
    response: dict[str, Any] = {
        "results": [
            {"title": "hiking", "data": [{"period": "2026-01-04", "ratio": 7.5},
                                         {"period": "2026-01-11", "ratio": 100}]},
            {"title": "camping", "data": []},
        ]
    }
    assert nt.series_by_topic(response) == {"hiking": [7.5, 100.0], "camping": []}


def test_naver_search_trend_sends_groups_and_keys_in_headers() -> None:
    """요청 본문에 그룹이 들어가고 키는 헤더로만 간다. 응답은 JSON 으로 돌아온다."""
    seen: dict[str, Any] = {}

    def opener(req: urllib.request.Request, timeout: float, context: Any) -> bytes:
        seen["body"] = json.loads(req.data.decode("utf-8"))  # type: ignore[union-attr]
        seen["id"] = req.get_header("X-ncp-apigw-api-key-id")
        return json.dumps({"results": []}).encode("utf-8")

    groups = [{"groupName": "hiking", "keywords": ["등산"]}]
    out = nt.search_trend("CID-FAKE", "SECRET-FAKE", "2026-01-04", "2026-01-11", groups,
                          opener=opener)
    assert out == {"results": []}
    assert seen["body"]["keywordGroups"] == groups
    assert seen["body"]["timeUnit"] == "week"
    assert seen["id"] == "CID-FAKE"


def test_naver_search_trend_rejects_too_many_groups() -> None:
    """그룹이 5개를 넘으면 호출 전에 오류."""
    groups = [{"groupName": str(i), "keywords": ["a"]} for i in range(6)]
    with pytest.raises(ValueError):
        nt.search_trend("c", "s", "2026-01-04", "2026-01-11", groups, opener=lambda *a: b"{}")


def test_naver_search_trend_http_error_keeps_only_status() -> None:
    """HTTP 오류는 상태 코드만 가진 예외로 바뀐다."""

    def opener(req: urllib.request.Request, timeout: float, context: Any) -> bytes:
        raise urllib.error.HTTPError(req.full_url, 429, "Too Many", None, None)

    groups = [{"groupName": "hiking", "keywords": ["등산"]}]
    with pytest.raises(nt.HubApiError) as info:
        nt.search_trend("c", "s", "2026-01-04", "2026-01-11", groups, opener=opener)
    assert info.value.status == 429
    assert "SECRET-FAKE" not in str(info.value)


def test_naver_series_by_topic_fills_empty_weeks_to_full_length() -> None:
    """검색이 0인 주는 응답 data 에서 빠지므로, 시작·끝 날짜로 주 목록을 만들어 0.0 으로 채운다."""
    start = date(2026, 1, 4)
    end = start + timedelta(weeks=55)
    response: dict[str, Any] = {
        "startDate": start.isoformat(),
        "endDate": end.isoformat(),
        "timeUnit": "week",
        "results": [
            {"title": "hiking", "data": [{"period": (start + timedelta(weeks=10)).isoformat(),
                                         "ratio": 42.0}]},
        ],
    }
    values = nt.series_by_topic(response)["hiking"]
    assert len(values) == 56
    assert values[10] == 42.0
    assert sum(1 for v in values if v != 0.0) == 1
