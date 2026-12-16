"""ego 스크롤 사이 쉼 테스트 (K). 실제 브라우저는 부르지 않는다 — 스크립트 본문만 본다."""

from __future__ import annotations

import pathlib

from pipeline.ego.search import build_script


def test_pacing_waits_between_scrolls(tmp_path: pathlib.Path) -> None:
    """휠 스크롤 뒤, 결과 읽기 전에 0.8~1.6초 무작위 쉼이 있다."""
    script = build_script("가짜 검색어", "none", tmp_path / "o.json")
    wheel = script.index("page.mouse.wheel")
    pause = script.index("setTimeout")
    result = script.index("const result")
    assert wheel < pause < result
    assert "800 + Math.floor(Math.random() * 800)" in script
