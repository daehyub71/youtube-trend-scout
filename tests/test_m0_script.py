"""M0 측정 스크립트 테스트 (G) — 대상 목록을 저장소 밖 파일에서 읽고, 스크립트에는 실제 이름 · id · 절대 경로가 없다."""

from __future__ import annotations

import importlib.util
import json
import pathlib
import re
import types

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "m0" / "measure_metrics.py"


def _load() -> types.ModuleType:
    spec = importlib.util.spec_from_file_location("measure_metrics_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_m0_script_has_no_absolute_user_path_or_channel_ids() -> None:
    """스크립트 본문에 /Users/ 경로나 채널 id 형태 문자열이 없다."""
    text = SCRIPT.read_text(encoding="utf-8")
    assert "/Users/" not in text
    assert re.search(r"UC[0-9A-Za-z_-]{20,}", text) is None


def test_m0_load_targets_reads_external_file(tmp_path: pathlib.Path) -> None:
    """대상 목록은 파일에서 순위순으로 읽고, 빈 핸들은 None 이다."""
    module = _load()
    path = tmp_path / "targets.json"
    path.write_text(json.dumps([
        {"rank": 2, "name": "둘째", "handle": "", "channel_id": "UC" + "b" * 22},
        {"rank": 1, "name": "첫째", "handle": "h1", "channel_id": "UC" + "a" * 22},
    ], ensure_ascii=False), encoding="utf-8")
    targets = module.load_targets(path)
    assert targets == [
        ("첫째", "h1", "UC" + "a" * 22),
        ("둘째", None, "UC" + "b" * 22),
    ]
