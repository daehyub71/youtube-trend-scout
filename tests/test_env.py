"""작은 .env 로더 테스트 — 주석 · 빈 줄 무시, 따옴표 벗기기. 가짜 값만 쓴다."""

from __future__ import annotations

import pathlib

from pipeline.env import load_env


def test_env_reads_pairs_and_skips_comments_and_blank_lines(tmp_path: pathlib.Path) -> None:
    """주석 · 빈 줄은 건너뛰고 KEY=VALUE 만 읽는다."""
    path = tmp_path / ".env"
    path.write_text("# 주석\n\nFAKE_A=alpha\n  FAKE_B = beta  \n", encoding="utf-8")
    assert load_env(path) == {"FAKE_A": "alpha", "FAKE_B": "beta"}


def test_env_strips_quotes_and_keeps_equals_in_value(tmp_path: pathlib.Path) -> None:
    """따옴표로 감싼 값은 따옴표를 벗기고, 값 안의 = 는 그대로 둔다."""
    path = tmp_path / ".env"
    path.write_text('FAKE_Q="quoted value"\nFAKE_EQ=a=b\nNOT_A_PAIR\n', encoding="utf-8")
    assert load_env(path) == {"FAKE_Q": "quoted value", "FAKE_EQ": "a=b"}


def test_env_missing_file_gives_empty_dict(tmp_path: pathlib.Path) -> None:
    """파일이 없으면 빈 dict."""
    assert load_env(tmp_path / "missing.env") == {}
