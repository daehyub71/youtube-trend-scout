"""paths.cache_dir 테스트 — 저장소 밖 자료 폴더."""

from __future__ import annotations

import pathlib

import pytest

from pipeline import paths


def test_paths_cache_dir_uses_env_var(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """환경변수 YTS_CACHE_DIR 가 있으면 그 폴더를 만들어 돌려준다."""
    target = tmp_path / "custom-cache"
    monkeypatch.setenv("YTS_CACHE_DIR", str(target))

    result = paths.cache_dir()

    assert result == target
    assert target.is_dir()


def test_paths_cache_dir_default_under_home(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """환경변수가 없으면 홈 아래 .cache/youtube-trend-scout 를 쓴다 (HOME 을 tmp 로 바꿔 격리)."""
    monkeypatch.delenv("YTS_CACHE_DIR", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))

    result = paths.cache_dir()

    assert result.parts[-2:] == (".cache", "youtube-trend-scout")
    assert result.is_dir()
    assert str(result).startswith(str(tmp_path))
