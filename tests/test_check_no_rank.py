"""scripts/check_no_rank.py 시험 — 순위 값이 있으면 실패, 비운 칸(null)은 통과."""

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_no_rank.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_no_rank", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_check_no_rank_null_placeholder_passes(tmp_path: Path) -> None:
    mod = _load()
    (tmp_path / "report.json").write_text(json.dumps({"growth": None, "title": "x"}), encoding="utf-8")
    (tmp_path / "page.html").write_text('<script>{\\"growth\\":null}</script>', encoding="utf-8")
    assert mod.scan([tmp_path]) == {}


def test_check_no_rank_json_value_fails(tmp_path: Path) -> None:
    mod = _load()
    sub = tmp_path / "episodes"
    sub.mkdir()
    (sub / "ep.json").write_text(json.dumps({"channels": [{"rank": 1}]}), encoding="utf-8")
    assert mod.scan([tmp_path]) == {"episodes/ep.json": ["rank"]}


def test_check_no_rank_escaped_text_value_fails(tmp_path: Path) -> None:
    mod = _load()
    (tmp_path / "page.txt").write_text('x \\"avg_views_recent\\": 1200 y', encoding="utf-8")
    assert mod.scan([tmp_path]) == {"page.txt": ["avg_views_recent"]}


def test_check_no_rank_missing_dir_is_error(tmp_path: Path) -> None:
    mod = _load()
    with pytest.raises(FileNotFoundError):
        mod.scan([tmp_path / "none"])
    assert mod.main([str(tmp_path / "none")]) == 2
