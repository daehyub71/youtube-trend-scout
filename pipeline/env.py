"""작은 .env 로더 — 표준 라이브러리만. 주석 · 빈 줄은 무시한다."""

from __future__ import annotations

from pathlib import Path


def load_env(path: Path) -> dict[str, str]:
    """KEY=VALUE 줄을 dict 로 읽는다. 파일이 없으면 빈 dict.

    Args:
        path: .env 파일 경로.

    Returns:
        키와 값(양쪽 따옴표는 벗긴다).
    """
    if not path.exists():
        return {}
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values
