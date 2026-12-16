"""ego 채널 정보 테스트 — 스크립트 모양, 소개 글 해석, 실행 실패 처리. 브라우저는 실행하지 않는다."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from pipeline.ego import search as search_mod
from pipeline.ego.channel import build_script, parse_about, read_about
from pipeline.ego.search import EgoError

_ABOUT_TEXT = (
    "설명\n"
    "인생은 도전의 연속! 매주 일요일 업로드\n"
    "링크\n"
    "인스타그램\n"
    "instagram.com/fake_xxx\n"
    "추가 정보\n"
    "이메일 주소 보기\n"
    "www.youtube.com/@SampleHandle\n"
    "대한민국\n"
    "가입일: 2017. 6. 8.\n"
    "구독자 28.5만명\n"
    "동영상 210개\n"
    "조회수 69,619,760회\n"
    "채널 공유\n"
    "사용자 신고"
)


def _fake_data(**overrides: Any) -> dict[str, Any]:
    """실제 채널이 아닌 가짜 화면 자료."""
    data: dict[str, Any] = {
        "canonical": "https://www.youtube.com/channel/UCfakeChannelId123",
        "title": "가짜 채널 이름 - YouTube",
        "about": _ABOUT_TEXT,
    }
    data.update(overrides)
    return data


def test_channel_build_script_channel_id_url(tmp_path: Path) -> None:
    """UC 로 시작하면 channel 경로의 about 주소를 쓴다."""
    script = build_script("UCfakeChannelId123", tmp_path / "c.json")
    assert "https://www.youtube.com/channel/UCfakeChannelId123/about" in script


@pytest.mark.parametrize("ref", ["/@fakeHandle", "@fakeHandle"])
def test_channel_build_script_handle_url(tmp_path: Path, ref: str) -> None:
    """/@ 또는 @ 로 시작하면 핸들 주소의 about 을 쓴다."""
    script = build_script(ref, tmp_path / "c.json")
    assert "https://www.youtube.com/@fakeHandle/about" in script


def test_channel_build_script_waits_for_about_and_writes(tmp_path: Path) -> None:
    """정보 칸을 기다린 뒤 canonical · title · about 을 파일에 쓰고 세션을 닫는다."""
    script = build_script("@fakeHandle", tmp_path / "c.json")
    assert "createTaskSpace(" in script
    assert "ytd-about-channel-renderer" in script
    assert "waitForFunction" in script
    assert "link[rel=canonical]" in script
    assert "task.finish({ keep: [] })" in script
    assert "waitForTimeout" not in script


def test_channel_parse_about_reads_fields() -> None:
    """설명 · 핸들 · 가입일 · 숫자 세 가지를 읽는다."""
    about = parse_about(_fake_data())
    assert about.channel_id == "UCfakeChannelId123"
    assert about.title == "가짜 채널 이름"
    assert about.handle == "@SampleHandle"
    assert about.description == "인생은 도전의 연속! 매주 일요일 업로드"
    assert about.subscribers == 285000
    assert about.video_count == 210
    assert about.view_count == 69619760
    assert about.joined == "2017-06-08"


def test_channel_parse_about_removes_email_from_description() -> None:
    """소개 글에 든 이메일은 저장 전에 지운다."""
    text = "설명\n문의 fake.person@example.com 환영\n링크\n"
    about = parse_about(_fake_data(about=text))
    assert "fake.person@example.com" not in about.description
    assert "[연락처 삭제]" in about.description


def test_channel_parse_about_missing_lines_give_defaults() -> None:
    """줄이 없으면 None 또는 빈 문자열."""
    about = parse_about(
        _fake_data(
            canonical="https://www.youtube.com/channel/UConlyId",
            title="짧은 채널 - YouTube",
            about="설명\n한 줄 소개",
        )
    )
    assert about.handle == ""
    assert about.joined == ""
    assert about.subscribers is None
    assert about.video_count is None
    assert about.view_count is None
    assert about.description == "한 줄 소개"


def test_channel_parse_about_without_canonical_raises() -> None:
    """canonical 이 없으면 채널 번호를 알 수 없어 ValueError."""
    with pytest.raises(ValueError):
        parse_about({"canonical": "", "title": "x", "about": ""})


class _Completed:
    """subprocess.CompletedProcess 대역."""

    def __init__(self, returncode: int) -> None:
        self.returncode = returncode


def _install_fake_run(
    monkeypatch: pytest.MonkeyPatch,
    *,
    returncode: int = 0,
    payload: dict[str, Any] | None = None,
) -> None:
    """subprocess.run 을 가짜로 바꾼다(결과 파일도 가짜로 쓴다)."""

    def fake_run(cmd: list[str], **kwargs: Any) -> _Completed:
        script = kwargs["input"]
        out_line = next(ln for ln in script.splitlines() if "writeFile(" in ln)
        out_path = Path(json.loads(out_line.split("writeFile(", 1)[1].split(",", 1)[0]))
        if payload is not None:
            out_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return _Completed(returncode)

    monkeypatch.setattr(search_mod.subprocess, "run", fake_run)


def test_channel_read_about_success(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """실행이 성공하면 파싱한 ChannelAbout 을 돌려준다."""
    _install_fake_run(monkeypatch, payload=_fake_data())
    about = read_about("UCfakeChannelId123", tmp_path / "c.json")
    assert about.channel_id == "UCfakeChannelId123"


def test_channel_read_about_nonzero_exit_raises(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """종료 코드가 0이 아니면 EgoError."""
    _install_fake_run(monkeypatch, returncode=2, payload=_fake_data())
    with pytest.raises(EgoError):
        read_about("@fakeHandle", tmp_path / "c.json")


def test_channel_read_about_missing_canonical_raises(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """파일은 있어도 canonical 이 없으면 EgoError 로 바뀐다."""
    _install_fake_run(monkeypatch, payload=_fake_data(canonical=""))
    with pytest.raises(EgoError):
        read_about("@fakeHandle", tmp_path / "c.json")


def test_channel_read_about_no_file_raises(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """결과 파일이 생기지 않으면 EgoError."""
    _install_fake_run(monkeypatch, payload=None)
    with pytest.raises(EgoError):
        read_about("@fakeHandle", tmp_path / "c.json")


def test_channel_read_about_timeout_raises(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """실행 시간 초과는 EgoError."""

    def fake_run(cmd: list[str], **kwargs: Any) -> _Completed:
        raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout", 0))

    monkeypatch.setattr(search_mod.subprocess, "run", fake_run)
    with pytest.raises(EgoError):
        read_about("@fakeHandle", tmp_path / "c.json")
