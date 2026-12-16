"""저장소 밖 자료 폴더 경로."""

from __future__ import annotations

import os
import pathlib

_ENV_KEY = "YTS_CACHE_DIR"
_DEFAULT_SUBDIR = pathlib.Path(".cache") / "youtube-trend-scout"


def cache_dir() -> pathlib.Path:
    """저장소 밖 자료 폴더를 돌려주고, 없으면 만든다.

    환경변수 ``YTS_CACHE_DIR`` 가 있으면 그 경로를, 없으면
    ``~/.cache/youtube-trend-scout`` 를 쓴다.

    Returns:
        자료 폴더의 경로 (존재하는 디렉토리).
    """
    override = os.environ.get(_ENV_KEY)
    path = pathlib.Path(override) if override else pathlib.Path.home() / _DEFAULT_SUBDIR
    path.mkdir(parents=True, exist_ok=True)
    return path
