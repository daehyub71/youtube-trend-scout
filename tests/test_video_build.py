"""영상 조립 CLI 시험 — 작업 폴더 · tl.js 는 임시 폴더, 외부 명령은 쓰지 않는다."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline import video_build
from pipeline.schema_io import episode_to_dict, script_to_dict
from tests.test_video_plan import _fixture


@pytest.fixture
def cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """저장소 밖 폴더를 임시 폴더로 바꾸고 가짜 편 자료를 쓴다."""
    root = tmp_path / "cache"
    monkeypatch.setenv("YTS_CACHE_DIR", str(root))
    ep, script = _fixture()
    base = root / "episodes" / ep.key
    base.mkdir(parents=True)
    (base / "episode.json").write_text(json.dumps(episode_to_dict(ep), ensure_ascii=False), encoding="utf-8")
    (base / "script.json").write_text(json.dumps(script_to_dict(script), ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(video_build, "AUDIO_DIR", tmp_path / "audio")
    return root


def test_video_build_tl_estimates_without_audio(cache: Path) -> None:
    """음성이 없으면 어림으로 tl.js 를 쓰고 0을 돌려준다."""
    assert video_build.main(["tl", "--episode", "fake-longform"]) == 0
    text = (cache / "video" / "fake-longform" / "tl.js").read_text(encoding="utf-8")
    assert text.startswith("window.TL = ")
    plan = video_build.read_tl(cache / "video" / "fake-longform")
    assert plan["scenes"][0]["key"] == "intro"
    assert plan["total"] > 0


def test_video_build_prep_writes_data_and_tts(cache: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """prep 은 data.js 와 tts.py 를 쓴다. show.html 이 없으면 경고만 한다."""
    monkeypatch.setattr(video_build, "SHOW_SRC", tmp_path / "missing.html")
    monkeypatch.setattr(video_build, "TOPIC_BG_DIR", tmp_path / "bg")
    assert video_build.main(["prep", "--episode", "fake-longform"]) == 0
    work = cache / "video" / "fake-longform"
    assert (work / "data.js").read_text(encoding="utf-8").startswith("window.EP = ")
    tts = (work / "tts.py").read_text(encoding="utf-8")
    assert 'PFX = "yts_fake_longform"' in tts
    assert not (work / "show.html").exists()


def test_video_build_mix_stops_without_audio(cache: Path, tmp_path: Path) -> None:
    """음성 파일이 없으면 mix 는 외부 명령 없이 1을 돌려준다."""
    video_build.main(["tl", "--episode", "fake-longform"])
    assert video_build.main(["mix", "--episode", "fake-longform"]) == 1


def test_video_build_apply_fixes_longest_first() -> None:
    """발음 고침은 긴 글부터 적용한다."""
    from pipeline.video_build import apply_fixes

    fixes = {"산타": "싼타", "산타는 가짜": "산 타는 가짜"}
    assert apply_fixes("구위는 산타는 가짜입니다.", fixes) == "구위는 산 타는 가짜입니다."
