"""시드 파일 읽기 테스트 (F). 저장소 밖 seeds.json 모양 {"topic": ["UC…"]}. 가짜 자료만 쓴다."""

from __future__ import annotations

import json
import pathlib

from pipeline.discover import load_seeds


def test_seed_file_reads_topic_list(tmp_path: pathlib.Path) -> None:
    """주제 키로 시드 목록을 읽고, 없는 주제 · 없는 파일은 빈 목록."""
    path = tmp_path / "seeds.json"
    path.write_text(json.dumps({"hiking": ["UC" + "x" * 22]}), encoding="utf-8")
    assert load_seeds(path, "hiking") == ["UC" + "x" * 22]
    assert load_seeds(path, "other") == []
    assert load_seeds(tmp_path / "missing.json", "hiking") == []
