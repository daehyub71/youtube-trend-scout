"""Store 본인 표현 태그 · 출연 확인 표 테스트 — 운영자 거절 유지 · auto 지우기 · 잘못된 status.

가짜 자료만 쓴다.
"""

from __future__ import annotations

import pathlib
import sqlite3

import pytest

from pipeline.attributes import SelfTag
from pipeline.store import Store

CH_A = "UCfakeAAAAAAAAAAAAAAAAAA"
NOW = "2026-12-01T00:00:00Z"
LATER = "2026-12-05T00:00:00Z"


@pytest.fixture
def store(tmp_path: pathlib.Path) -> Store:
    """tmp 경로에 새 저장소를 열어 준다."""
    s = Store(tmp_path / "attrs.sqlite")
    yield s
    s.close()


def _tag(attr: str, value: str) -> SelfTag:
    """가짜 태그 한 건을 만든다."""
    return SelfTag(attr=attr, value=value, evidence="가짜 근거 문장", source_field="description")


def test_store_replace_keeps_rejected_tag_rejected(store: Store) -> None:
    """운영자가 거절한 태그는 다시 찾아도 되살아나지 않는다."""
    store.replace_self_tags(CH_A, [_tag("gender", "female")], NOW)
    store.set_tag_status(CH_A, "gender", "female", "rejected", NOW)

    store.replace_self_tags(CH_A, [_tag("gender", "female")], LATER)

    assert store.self_tags(CH_A) == []
    rows = store.self_tags(CH_A, include_rejected=True)
    assert [(r["attr"], r["value"], r["status"]) for r in rows] == [("gender", "female", "rejected")]


def test_store_replace_removes_auto_tags_not_found_again(store: Store) -> None:
    """새 목록에 없어진 auto 태그는 지운다."""
    store.replace_self_tags(CH_A, [_tag("gender", "female")], NOW)

    store.replace_self_tags(CH_A, [_tag("gender", "male")], LATER)

    values = [(r["attr"], r["value"]) for r in store.self_tags(CH_A)]
    assert values == [("gender", "male")]


def test_store_set_tag_status_rejects_invalid_status(store: Store) -> None:
    """태그 status 는 auto · rejected 만 받는다."""
    store.replace_self_tags(CH_A, [_tag("gender", "female")], NOW)
    with pytest.raises(ValueError):
        store.set_tag_status(CH_A, "gender", "female", "target", NOW)


def test_store_eligibility_roundtrip_and_invalid_status(store: Store) -> None:
    """출연 확인은 target · skip 만 받고, 저장 · 읽기 · 지우기가 된다."""
    with pytest.raises(ValueError):
        store.set_eligibility(CH_A, "hiking-female", "maybe", "", NOW)

    store.set_eligibility(CH_A, "hiking-female", "skip", "운영자 메모", NOW)
    got = store.get_eligibility(CH_A, "hiking-female")
    assert got is not None
    assert got["status"] == "skip"
    assert got["note"] == "운영자 메모"

    store.clear_eligibility(CH_A, "hiking-female")
    assert store.get_eligibility(CH_A, "hiking-female") is None


def test_store_migrates_old_db_without_new_tables(tmp_path: pathlib.Path) -> None:
    """옛 DB(새 표가 없는 파일)를 열면 새 표가 생긴다."""
    path = tmp_path / "old.sqlite"
    conn = sqlite3.connect(str(path))
    conn.execute("CREATE TABLE channels (channel_id TEXT PRIMARY KEY)")
    conn.commit()
    conn.close()

    with Store(path) as s:
        s.replace_self_tags(CH_A, [_tag("gender", "female")], NOW)
        assert [r["value"] for r in s.self_tags(CH_A)] == ["female"]
