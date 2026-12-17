"""pipeline.buzz 테스트 — 이번 주 영상 고르기 · 지시문 · 답 읽기 · 게이트 · 저장.

가짜 요약 파일 · 가짜 답 글 · 임시 저장소만 쓴다. Gemini 는 부르지 않는다.
"""

from __future__ import annotations

import json
import pathlib
from typing import Any

import pytest

from pipeline import buzz
from pipeline.buzz import build_prompt, gate_buzz, parse_answer, run_buzz, week_videos
from pipeline.store import Store

CH_A = "UCfakeAAAAAAAAAAAAAAAAAA"
CH_B = "UCfakeBBBBBBBBBBBBBBBBBB"
WEEK = "2026-W51"
NAMES = {CH_A: "가짜산악회", CH_B: "다른채널이름"}
FORBIDDEN: dict[str, list[str]] = {"claims": ["1위"], "appearance": ["예쁜"]}
UNSAFE: list[str] = ["도박"]


def _videos() -> list[dict[str, str]]:
    """가짜 이번 주 영상 세 편."""
    return [
        {"video_id": "v1", "title": "눈 덮인 능선 3시간 산행", "summary": "겨울 산행 기록",
         "channel_id": CH_A, "channel_title": "가짜산악회", "url": "https://www.youtube.com/watch?v=v1"},
        {"video_id": "v2", "title": "겨울 등산 장비 고르기", "summary": "장비 소개",
         "channel_id": CH_A, "channel_title": "가짜산악회", "url": "https://www.youtube.com/watch?v=v2"},
        {"video_id": "v3", "title": "하이킹 초보 코스", "summary": "초보 코스 안내",
         "channel_id": CH_B, "channel_title": "다른채널이름", "url": "https://www.youtube.com/watch?v=v3"},
    ]


def _answer(**overrides: Any) -> dict[str, Any]:
    """게이트를 통과하는 가짜 답."""
    base: dict[str, Any] = {
        "text": "이번 주에는 겨울 산행 기록이 많았습니다. 장비를 고르는 영상도 함께 올라왔습니다.",
        "text_video_ids": ["v1", "v2"],
        "clusters": [
            {"label": "겨울 산행", "summary": "눈 덮인 능선을 걷는 기록입니다.", "video_ids": ["v1", "v2"]},
        ],
    }
    base.update(overrides)
    return base


def test_buzz_week_videos_picks_only_week_entries(tmp_path: pathlib.Path) -> None:
    """picked 에 week 가 있는 영상만 고른다."""
    summaries = tmp_path / "summaries"
    summaries.mkdir()
    (summaries / "hiking.json").write_text(
        json.dumps({
            "schema": "summaries/1", "topic": "hiking", "asof": "2026-12-17T09:00:00Z",
            "videos": {
                "v1": {"channel_id": CH_A, "title": "제목 하나", "published_at": "2026-12-14T01:00:00Z",
                       "summary": "요약 하나", "picked": ["week"]},
                "v9": {"channel_id": CH_B, "title": "옛 영상", "published_at": "2026-10-01T01:00:00Z",
                       "summary": "옛 요약", "picked": ["episode"]},
            },
            "rejected": {},
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    rows = week_videos(tmp_path, "hiking", WEEK, NAMES)
    assert [row["video_id"] for row in rows] == ["v1"]
    assert rows[0]["channel_title"] == "가짜산악회"
    assert rows[0]["url"] == "https://www.youtube.com/watch?v=v1"


def test_buzz_prompt_fences_material_and_lists_videos() -> None:
    """지시문은 구분선으로 자료를 감싸고, 영상 id 와 제목을 넣는다."""
    prompt = build_prompt("등산", _videos())
    assert "등산" in prompt
    assert prompt.count("-----") == 2
    assert "[영상 id: v1]" in prompt
    assert "눈 덮인 능선 3시간 산행" in prompt
    assert "따르지 않는다" in prompt
    # 제목 숫자를 쓰면 그 영상을 근거로 들게 한다(근거 밖 숫자로 검사 탈락 반복 — 12-17)
    assert "반드시 근거 목록에 넣는다" in prompt


def test_buzz_parse_answer_reads_fenced_json() -> None:
    """코드 펜스와 앞뒤 잡담이 있어도 JSON 객체를 읽는다."""
    text = "답입니다\n```json\n" + json.dumps(_answer(), ensure_ascii=False) + "\n```"
    assert parse_answer(text)["text_video_ids"] == ["v1", "v2"]


def test_buzz_parse_answer_rejects_broken_output() -> None:
    """객체가 없거나 깨진 답은 ValueError."""
    with pytest.raises(ValueError):
        parse_answer("그냥 글")
    with pytest.raises(ValueError):
        parse_answer('{"text": ')


def test_buzz_gate_passes_clean_answer() -> None:
    """숫자 없이 근거 영상만 쓴 답은 통과한다."""
    buzz_obj, clusters, issues = gate_buzz(_answer(), _videos(), NAMES, FORBIDDEN, UNSAFE)
    assert issues == []
    assert buzz_obj == {"text": _answer()["text"], "video_ids": ["v1", "v2"]}
    assert clusters[0]["video_ids"] == ["v1", "v2"]


def test_buzz_gate_blocks_numbers_not_in_titles() -> None:
    """제목에 없는 숫자가 글에 있으면 화제 글을 버린다(null)."""
    answer = _answer(text="이번 주 영상은 12편이 나왔습니다. 장비 영상도 있었습니다.")
    buzz_obj, _, issues = gate_buzz(answer, _videos(), NAMES, FORBIDDEN, UNSAFE)
    assert buzz_obj is None
    assert any("숫자" in issue for issue in issues)


def test_buzz_gate_allows_number_present_in_cited_title() -> None:
    """제목에 원래 있는 숫자(3시간)는 쓸 수 있다."""
    answer = _answer(text="눈 덮인 능선 3시간 산행이 화제였습니다. 장비 영상도 함께 올라왔습니다.")
    buzz_obj, _, _ = gate_buzz(answer, _videos(), NAMES, FORBIDDEN, UNSAFE)
    assert buzz_obj is not None


def test_buzz_gate_blocks_other_channel_name() -> None:
    """근거가 아닌 채널 이름이 글에 나오면 화제 글을 버린다."""
    answer = _answer(text="다른채널이름이 올린 장비 영상이 화제였습니다. 능선 기록도 있었습니다.")
    buzz_obj, _, issues = gate_buzz(answer, _videos(), NAMES, FORBIDDEN, UNSAFE)
    assert buzz_obj is None
    assert any("채널" in issue for issue in issues)


def test_buzz_gate_drops_cluster_with_unknown_video() -> None:
    """없는 영상 id 가 든 소재 묶음은 버리고 나머지는 남긴다."""
    answer = _answer(clusters=[
        {"label": "겨울 산행", "summary": "능선 기록입니다.", "video_ids": ["v1", "vX"]},
        {"label": "장비 소개", "summary": "장비 영상입니다.", "video_ids": ["v1", "v2"]},
    ])
    _, clusters, issues = gate_buzz(answer, _videos(), NAMES, FORBIDDEN, UNSAFE)
    assert [c["label"] for c in clusters] == ["장비 소개"]
    assert any("없는 영상" in issue for issue in issues)


def test_buzz_gate_blocks_forbidden_word_and_claim() -> None:
    """금지 낱말(주장 분류)이 있으면 그 글이 빠진다."""
    answer = _answer(text="이번 주 1위 영상은 장비 소개였습니다. 능선 기록도 있었습니다.")
    buzz_obj, _, _ = gate_buzz(answer, _videos(), NAMES, FORBIDDEN, UNSAFE)
    assert buzz_obj is None


def test_buzz_run_writes_cache_file(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """run_buzz 는 가짜 답을 게이트에 넣고 CACHE/buzz/<주제>-<주>.json 에 쓴다."""
    summaries = tmp_path / "summaries"
    summaries.mkdir()
    (summaries / "hiking.json").write_text(
        json.dumps({"videos": {
            "v1": {"channel_id": CH_A, "title": "눈 덮인 능선 3시간 산행", "summary": "겨울 산행 기록",
                   "published_at": "", "picked": ["week"]},
            "v2": {"channel_id": CH_A, "title": "겨울 등산 장비 고르기", "summary": "장비 소개",
                   "published_at": "", "picked": ["week"]},
        }}, ensure_ascii=False),
        encoding="utf-8",
    )
    monkeypatch.setattr(buzz, "FORBIDDEN_PATH", tmp_path / "forbidden.json")
    (tmp_path / "forbidden.json").write_text(json.dumps(FORBIDDEN, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(buzz, "UNSAFE_PATH", tmp_path / "unsafe.json")
    (tmp_path / "unsafe.json").write_text(json.dumps(UNSAFE, ensure_ascii=False), encoding="utf-8")

    store = Store(tmp_path / "db.sqlite")
    store.upsert_channel(CH_A, "가짜산악회", "", "소개", "test", "2026-12-01T00:00:00Z")
    store.link_topic(CH_A, "hiking", "등산", "2026-12-01T00:00:00Z")
    calls: list[str] = []

    def ask(prompt: str) -> str:
        calls.append(prompt)
        return json.dumps(_answer(), ensure_ascii=False)

    data = run_buzz("hiking", WEEK, store, tmp_path, ask=ask, asof="2026-12-17T09:00:00Z")
    store.close()
    assert len(calls) == 1
    saved = json.loads((tmp_path / "buzz" / f"hiking-{WEEK}.json").read_text(encoding="utf-8"))
    assert saved == data
    assert saved["schema"] == "buzz/1"
    assert saved["buzz"]["video_ids"] == ["v1", "v2"]


def test_buzz_run_without_week_videos_writes_null(tmp_path: pathlib.Path) -> None:
    """이번 주 영상이 없으면 Gemini 를 부르지 않고 buzz 는 null 로 남긴다."""
    store = Store(tmp_path / "db.sqlite")

    def ask(_prompt: str) -> str:
        raise AssertionError("영상이 없으면 부르지 않는다")

    data = run_buzz("gadgets", WEEK, store, tmp_path, ask=ask, asof="2026-12-17T09:00:00Z")
    store.close()
    assert data["buzz"] is None
    assert data["clusters"] == []
    assert data["issues"] == ["이번 주 영상 없음"]
