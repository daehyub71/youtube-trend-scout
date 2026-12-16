"""구글 트렌드 화면 파서 테스트 — 원문 두 벌(legacy · new)과 스크립트 모양. 브라우저는 실행하지 않는다."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pipeline.ego import trends as trends_mod
from pipeline.ego.trends import (
    TrendsPage,
    TrendsParseError,
    build_script,
    legacy_url,
    new_url,
    parse_trends_text,
    read_trends,
)

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "trends"


def _load(name: str) -> str:
    """시험 원문을 읽는다."""
    return (FIXTURE_DIR / name).read_text(encoding="utf-8")


def test_trends_parse_legacy_series() -> None:
    """legacy 원문의 일별 값 목록은 90개 남짓이고 처음 83, 마지막 49 다."""
    page = parse_trends_text(_load("legacy_explore.txt"))
    assert page.layout == "legacy"
    assert len(page.series) >= 85
    assert page.series[0] == 83
    assert page.series[-1] == 49


def test_trends_parse_legacy_rising_queries() -> None:
    """legacy 연관 검색어 5개 — 급등은 breakout, 수치는 change_pct."""
    page = parse_trends_text(_load("legacy_explore.txt"))
    assert len(page.rising_queries) == 5
    first = page.rising_queries[0]
    assert first.text == "주말 등산"
    assert first.breakout is True
    assert first.change_pct is None
    second = page.rising_queries[1]
    assert second.text == "겨울 등산 바지"
    assert second.change_pct == 1050
    assert second.breakout is False


def test_trends_parse_legacy_rising_topics() -> None:
    """legacy 관련 주제 5개 — 둘째는 내장산 1150%."""
    page = parse_trends_text(_load("legacy_explore.txt"))
    assert len(page.rising_topics) == 5
    assert page.rising_topics[1].text == "내장산 - 대한민국의 산"
    assert page.rising_topics[1].change_pct == 1150
    assert page.prev_period_pct is None
    assert page.yoy_pct is None


def test_trends_parse_new_summary() -> None:
    """new 원문: 이전 3개월 대비 20, 전년 동기 대비 10, 일별 목록은 비어 있다."""
    page = parse_trends_text(_load("new_explore.txt"))
    assert page.layout == "new"
    assert page.prev_period_pct == 20
    assert page.yoy_pct == 10
    assert page.series == []
    assert page.rising_queries == []
    assert page.rising_topics == []


def test_trends_parse_new_negative_and_invisible_marks() -> None:
    """음수 요약(-9%) 과 보이지 않는 문자(U+200E)가 섞여도 숫자를 읽는다."""
    raw = _load("new_explore.txt").replace("+20%", "‎-9%").replace("+10%", "‎+10%")
    page = parse_trends_text(raw)
    assert page.layout == "new"
    assert page.prev_period_pct == -9
    assert page.yoy_pct == 10


def test_trends_parse_unknown_layout_raises() -> None:
    """일별 표도 요약 수치도 없는 글은 오류다."""
    with pytest.raises(TrendsParseError):
        parse_trends_text("이 페이지에는 트렌드 자료가 없습니다.")


def test_trends_urls() -> None:
    """legacy · new 주소는 검색어를 퍼센트 인코딩하고 고정 인자를 붙인다."""
    term = "등산"
    assert legacy_url(term) == (
        "https://trends.google.co.kr/trends/explore?date=today%203-m&geo=KR"
        "&gprop=youtube&hl=ko&q=%EB%93%B1%EC%82%B0"
    )
    assert new_url(term) == (
        "https://trends.google.co.kr/explore?q=%EB%93%B1%EC%82%B0"
        "&geo=KR&date=today%203-m&gprop=youtube&hl=ko"
    )


def test_trends_build_script_escapes_term() -> None:
    """검색어에 따옴표로 스크립트를 깨는 글을 넣어도 문자열 안에만 머문다."""
    term = '"); evil("'
    script = build_script(term, Path("/tmp/out.json"))
    assert '"); evil("' not in script
    assert json.dumps(legacy_url(term), ensure_ascii=False) in script
    assert json.dumps(new_url(term), ensure_ascii=False) in script


def test_trends_build_script_finishes_task() -> None:
    """스크립트는 작업 공간을 keep 없이 끝낸다."""
    script = build_script("등산", Path("/tmp/out.json"))
    assert "createTaskSpace" in script
    assert "await task.finish({ keep: [] })" in script
    assert "구글 트렌드 화면 읽기" in script


def test_trends_read_trends_uses_run_ego_script(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """read_trends 는 run_ego_script 결과의 text 를 파싱한다(ego 는 가짜 실행)."""
    captured: dict[str, Any] = {}

    def fake_run(script: str, out_path: Path) -> dict[str, Any]:
        captured["out_path"] = out_path
        return {"url": "https://example.test", "text": _load("new_explore.txt")}

    monkeypatch.setattr(trends_mod, "run_ego_script", fake_run)
    page = read_trends("등산", tmp_path)
    assert page.layout == "new"
    assert page.yoy_pct == 10
    out_path = captured["out_path"]
    assert out_path.parent == tmp_path
    assert out_path.suffix == ".json"
    assert out_path.stem.isascii()


def test_trends_parse_new_breakout_is_flagged_and_not_a_number() -> None:
    """「급등 · >5,000% · (이전 3개월 대비)」 는 5000 이 아니라 급등 표시다."""
    text = "관심도\n급등\narrow_upward\n>5,000%\n(이전 3개월 대비)\n전년 동기 대비\n+10%\n"
    page = parse_trends_text(text)
    assert page.layout == "new"
    assert page.prev_period_breakout is True
    assert page.prev_period_pct is None


def test_trends_breakout_defaults_to_false() -> None:
    """새 필드는 맨 뒤 기본값 False 라서 기존 생성 방식이 그대로 동작한다."""
    page = TrendsPage("new", [], [], [], 20, None)
    assert page.prev_period_breakout is False


def test_trends_build_script_waits_for_summary_instead_of_fixed_nine_seconds() -> None:
    """새 탐색 화면은 요약이 뜰 때까지 기다린다(시간 초과는 무시) 뒤 2초 더 쉰다."""
    script = build_script("등산", Path("/tmp/out.json"))
    assert "waitForFunction" in script
    assert 'includes("대비)")' in script
    assert "timeout: 15000" in script
    assert "catch" in script
    assert "9000" not in script
    assert "2000" in script
