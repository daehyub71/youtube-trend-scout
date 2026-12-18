"""ego-browser 스크립트 실행기 — 결과 JSON 을 읽어 돌려준다(구글 트렌드 화면 읽기가 쓴다).

유튜브 화면 읽기는 하지 않는다(SPEC D67 — 새 채널 찾기는 YouTube Data API 검색).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

EGO_TIMEOUT_SECONDS = 120


class EgoError(RuntimeError):
    """ego-browser 실행이 실패했을 때 발생한다."""


def run_ego_script(script: str, out_path: Path) -> dict[str, Any]:
    """ego-browser 로 스크립트를 실행하고 out_path 의 JSON 을 읽는다.

    Args:
        script: ego-browser nodejs 에 stdin 으로 넘길 본문.
        out_path: 스크립트가 결과를 쓰는 절대 경로.

    Returns:
        결과 JSON 의 최상위 dict.

    Raises:
        EgoError: 실행 실패 · 종료 코드 오류 · 파일 없음 · JSON 오류.
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.unlink(missing_ok=True)
    try:
        proc = subprocess.run(
            ["ego-browser", "nodejs"],
            input=script,
            text=True,
            capture_output=True,
            check=False,
            timeout=EGO_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise EgoError(f"ego-browser 실행 실패: {exc}") from exc
    if proc.returncode != 0:
        raise EgoError(f"ego-browser 종료 코드 {proc.returncode}")
    if not out_path.exists():
        raise EgoError("결과 파일이 생기지 않았다")
    try:
        data = json.loads(out_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EgoError(f"결과 파일을 읽을 수 없다: {exc}") from exc
    if not isinstance(data, dict):
        raise EgoError("결과 파일 최상위가 객체가 아니다")
    return data
