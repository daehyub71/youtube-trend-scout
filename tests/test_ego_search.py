"""ego 검색 테스트 — 스크립트 모양, 결과 해석, 실행 실패 처리. 브라우저는 실행하지 않는다."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from pipeline.ego import search as search_mod
from pipeline.ego.search import (
    FILTERS,
    EgoError,
    build_script,
    parse_result,
)


def _fake_data() -> dict[str, Any]:
    """실제 채널이 아닌 가짜 화면 자료."""
    return {
        "q": "샘플 주제",
        "fn": "none",
        "vids": [
            {
                "href": "/watch?v=AAA111&pp=x",
                "title": "가짜 영상 하나",
                "channel": "가짜채널A",
                "channelHref": "/@fakeA",
                "meta": ["3.2만", "13시간 전"],
            },
            {
                "href": "/shorts/SHORT1",
                "title": "쇼츠 칸",
                "channel": "가짜채널A",
                "channelHref": "/@fakeA",
                "meta": ["9천", "1일 전"],
            },
            {
                "href": "/watch?v=AAA111&pp=y",
                "title": "같은 영상 중복",
                "channel": "가짜채널A",
                "channelHref": "/@fakeA",
                "meta": ["3.2만", "13시간 전"],
            },
            {
                "href": "/watch?v=BBB222",
                "title": "메타 빠진 영상",
                "channel": "가짜채널B",
                "channelHref": "/@fakeB",
                "meta": [],
            },
        ],
        "chans": [
            {
                "href": "/@fakeC",
                "text": "가짜채널C @fakeC•구독자 4.6만명 소개글 한 줄 구독",
            },
            {"href": "/@fakeC", "text": "가짜채널C @fakeC•구독자 4.6만명 중복"},
            {"href": "", "text": "href 없음"},
        ],
    }


def test_search_filters_map_to_youtube_sp_values() -> None:
    """필터 이름은 실측한 유튜브 sp 값으로 고정돼 있다."""
    assert FILTERS == {
        "none": "",
        "week": "EgQIAxAB",
        "month_views": "CAMSBAgEEAE%3D",
        "channel": "EgIQAg%3D%3D",
    }


def test_search_build_script_embeds_quoted_query_as_json_literal(tmp_path: Path) -> None:
    """검색어의 따옴표는 JSON 문자열 리터럴로 들어가 스크립트가 깨지지 않는다."""
    query = '그대 "여성" \'등산\''
    script = build_script(query, "week", tmp_path / "out.json")
    assert json.dumps(query, ensure_ascii=False) in script


def test_search_build_script_contains_sp_value_and_task_frame(tmp_path: Path) -> None:
    """sp 값이 URL에 들어가고, 옛 API 대신 createTaskSpace 와 finish 를 쓴다."""
    script = build_script("주제", "month_views", tmp_path / "out.json")
    assert "CAMSBAgEEAE%3D" in script
    assert "encodeURIComponent" in script
    assert "createTaskSpace(" in script
    assert "taskSpace(" not in script.replace("createTaskSpace(", "")
    assert "task.finish({ keep: [] })" in script
    assert "waitForTimeout" not in script
    assert "waitForFunction" in script


def test_search_build_script_no_sp_for_none_filter(tmp_path: Path) -> None:
    """기본 필터(none)는 sp 파라미터를 붙이지 않는다."""
    script = build_script("주제", "none", tmp_path / "out.json")
    assert "&sp=" not in script
    assert "CAMSBAgEEAE" not in script


def test_search_parse_result_videos_skip_shorts_and_dedupe() -> None:
    """쇼츠는 건너뛰고 같은 video_id 는 첫 것만 남긴다."""
    videos, _ = parse_result(_fake_data())
    assert [v.video_id for v in videos] == ["AAA111", "BBB222"]
    first = videos[0]
    assert first.title == "가짜 영상 하나"
    assert first.channel_name == "가짜채널A"
    assert first.channel_href == "/@fakeA"
    assert first.views == 32000
    assert first.age_text == "13시간 전"
    assert first.query == "샘플 주제"
    assert first.filter_name == "none"


def test_search_parse_result_missing_meta_gives_none_and_empty_age() -> None:
    """메타가 비면 views 는 None, age_text 는 빈 문자열."""
    videos, _ = parse_result(_fake_data())
    missing = videos[1]
    assert missing.views is None
    assert missing.age_text == ""


def test_search_parse_result_channels_parse_name_and_subscribers() -> None:
    """채널 칸은 이름 · 구독자 수를 읽고 href 없는 칸과 중복을 버린다."""
    _, channels = parse_result(_fake_data())
    assert len(channels) == 1
    card = channels[0]
    assert card.channel_href == "/@fakeC"
    assert card.name == "가짜채널C"
    assert card.subscribers == 46000
    assert card.query == "샘플 주제"


def test_search_parse_result_is_pure() -> None:
    """같은 자료를 두 번 넣어도 결과가 같고 입력을 바꾸지 않는다."""
    data = _fake_data()
    before = json.dumps(data, ensure_ascii=False, sort_keys=True)
    first = parse_result(data)
    second = parse_result(data)
    assert first == second
    assert json.dumps(data, ensure_ascii=False, sort_keys=True) == before


class _Completed:
    """subprocess.CompletedProcess 대역."""

    def __init__(self, returncode: int) -> None:
        self.returncode = returncode


def _install_fake_run(
    monkeypatch: pytest.MonkeyPatch,
    *,
    returncode: int = 0,
    payload: dict[str, Any] | None = None,
    write_file: bool = True,
) -> list[dict[str, Any]]:
    """subprocess.run 을 가짜로 바꾸고 호출 기록을 돌려준다."""
    calls: list[dict[str, Any]] = []

    def fake_run(cmd: list[str], **kwargs: Any) -> _Completed:
        calls.append({"cmd": cmd, **kwargs})
        script = kwargs["input"]
        out_line = next(ln for ln in script.splitlines() if "writeFile(" in ln)
        out_path = Path(json.loads(out_line.split("writeFile(", 1)[1].split(",", 1)[0]))
        if write_file and payload is not None:
            out_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return _Completed(returncode)

    monkeypatch.setattr(search_mod.subprocess, "run", fake_run)
    return calls


def test_search_search_success_returns_parsed_results(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """실행이 성공하면 결과 파일을 읽어 파싱한 값을 돌려준다."""
    calls = _install_fake_run(monkeypatch, payload=_fake_data())
    videos, channels = search_mod.search("샘플 주제", "none", tmp_path / "s.json")
    assert [v.video_id for v in videos] == ["AAA111", "BBB222"]
    assert len(channels) == 1
    assert calls[0]["cmd"] == ["ego-browser", "nodejs"]
    assert calls[0]["timeout"] == 120


def test_search_search_nonzero_exit_raises(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """종료 코드가 0이 아니면 EgoError."""
    _install_fake_run(monkeypatch, returncode=3, payload=_fake_data())
    with pytest.raises(EgoError):
        search_mod.search("샘플 주제", "none", tmp_path / "s.json")


def test_search_search_missing_file_raises(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """종료는 0이지만 결과 파일이 없으면 EgoError."""
    _install_fake_run(monkeypatch, write_file=False)
    with pytest.raises(EgoError):
        search_mod.search("샘플 주제", "none", tmp_path / "s.json")


def test_search_search_zero_results_raises(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """영상과 채널이 모두 0건이면 EgoError."""
    _install_fake_run(monkeypatch, payload={"q": "x", "fn": "none", "vids": [], "chans": []})
    with pytest.raises(EgoError):
        search_mod.search("샘플 주제", "none", tmp_path / "s.json")


def test_search_search_timeout_raises(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """실행 시간 초과는 EgoError 로 바뀐다."""

    def fake_run(cmd: list[str], **kwargs: Any) -> _Completed:
        raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout", 0))

    monkeypatch.setattr(search_mod.subprocess, "run", fake_run)
    with pytest.raises(EgoError):
        search_mod.search("샘플 주제", "none", tmp_path / "s.json")
