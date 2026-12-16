"""pipeline.attributes 테스트 — 본인 표현 태그 찾기(짧은 패턴 경계 · 제외 · 영상 2편 규칙 · 모순).

가짜 자료만 쓴다(실제 채널 이름 · 실제 소개 글 금지).
"""

from __future__ import annotations

import json
import pathlib
from typing import Any

import pytest

from pipeline.attributes import find_self_tags, load_rules

RULES: dict[str, Any] = {
    "gender": {
        "female": {"label": "여성", "patterns": ["여자", "여성", "언니", "걸"],
                   "exclude": ["여자친구", "여친", "여자들", "여자 친구"]},
        "male": {"label": "남성", "patterns": ["남자", "남성", "아재", "형"],
                 "exclude": ["남자친구", "남친", "남편", "남자 친구"]},
    },
    "group": {
        "solo": {"label": "혼자", "patterns": ["혼자", "혼산", "솔로", "1인"],
                 "exclude": ["혼자서도", "혼자 아닌"]},
        "family": {"label": "가족", "patterns": ["가족", "아이와", "육아"], "exclude": []},
    },
}


def _pairs(tags: list[Any]) -> set[tuple[str, str]]:
    """태그 목록을 (attr, value) 집합으로 바꾼다."""
    return {(t.attr, t.value) for t in tags}


def test_attributes_short_pattern_matches_only_at_word_boundary() -> None:
    """짧은 패턴 「걸」은 앞뒤가 한글이 아닐 때만, 「걸그룹」 「걸어서」에는 걸리지 않는다."""
    assert _pairs(find_self_tags("캠핑 걸 브이로그", "", [], RULES)) == {("gender", "female")}
    assert find_self_tags("걸그룹 덕질 채널", "", [], RULES) == []
    assert find_self_tags("걸어서 산행 채널", "", [], RULES) == []


def test_attributes_short_pattern_allows_particle_after() -> None:
    """짧은 패턴 뒤에 조사(이·은·의 등)만 붙으면 일치한다."""
    assert _pairs(find_self_tags("걸이 떠나는 산행", "", [], RULES)) == {("gender", "female")}


def test_attributes_exclude_blocks_match() -> None:
    """제외 낱말이 일치 자리를 덮으면 무시한다(「여자친구」의 「여자」)."""
    assert find_self_tags("여자친구와 떠나는 산행", "", [], RULES) == []
    assert find_self_tags("여자 친구 동행 산행", "", [], RULES) == []


def test_attributes_video_titles_need_two_videos() -> None:
    """영상 제목은 같은 값이 2편 이상에서 나올 때만 채택한다."""
    one = find_self_tags("", "", ["여자 혼자 산행", "장비 리뷰"], RULES)
    assert one == []
    two = find_self_tags("", "", ["여자 혼자 산행", "여자 텐트 후기"], RULES)
    assert _pairs(two) == {("gender", "female")}
    assert two[0].source_field == "video_title"


def test_attributes_priority_channel_title_over_description() -> None:
    """같은 (attr, value) 는 근거 하나만, 채널 제목 > 소개 > 영상 제목 순서로 고른다."""
    tags = find_self_tags("여자 산행 채널", "여성 산행 기록", [], RULES)
    female = [t for t in tags if t.value == "female"]
    assert len(female) == 1
    assert female[0].source_field == "channel_title"


def test_attributes_conflict_within_attr_drops_attr() -> None:
    """같은 attr 에서 서로 다른 값이 나오면 그 attr 은 태그를 내지 않는다."""
    assert find_self_tags("여자 산행", "남자 산행 기록", [], RULES) == []


def test_attributes_group_allows_multiple_values() -> None:
    """group 은 여러 값을 함께 낼 수 있다."""
    tags = find_self_tags("혼자 가족과 산행", "", [], RULES)
    assert _pairs(tags) == {("group", "solo"), ("group", "family")}


def test_attributes_evidence_is_snippet_and_has_no_contacts() -> None:
    """근거는 일치 자리 앞뒤 20자 안이며, 연락처 값은 빠진 글에서 뽑는다."""
    desc = "문의 sample.user@example.com 여자 혼자 산행을 기록합니다"
    tags = find_self_tags("", desc, [], RULES)
    female = next(t for t in tags if t.value == "female")
    assert "여자" in female.evidence
    assert "@" not in female.evidence
    assert len(female.evidence) <= 2 * 20 + len("여자")


def test_attributes_load_rules_reads_json(tmp_path: pathlib.Path) -> None:
    """load_rules 는 JSON 파일을 사전으로 읽는다."""
    path = tmp_path / "rules.json"
    path.write_text(json.dumps(RULES, ensure_ascii=False), encoding="utf-8")
    assert load_rules(path) == RULES


def test_attributes_real_config_loads_and_excludes_partner_word() -> None:
    """실제 config/attributes.json 이 읽히고, 「여자친구」는 여성 표현으로 잡지 않는다."""
    root = pathlib.Path(__file__).resolve().parents[1]
    rules = load_rules(root / "config" / "attributes.json")
    assert find_self_tags("여자친구와 함께하는 산행", "", [], rules) == []
    assert _pairs(find_self_tags("여성 등산 기록", "", [], rules)) == {("gender", "female")}


REAL_RULES_PATH = pathlib.Path(__file__).resolve().parents[1] / "config" / "attributes.json"


@pytest.mark.parametrize(
    "video_title",
    [
        "진영·민경 언니와 떠나는 등산",
        "20대 시절 여자 전화번호 공개",
        "요즘 난리 난 여자 등산 유튜버 TOP10",
        "여자 넷이 부산 가서 먹방",
        "100년째 20살 얼굴로 사는 남자",
        "티켓을 판매한 남자 이야기",
    ],
)
def test_attributes_video_title_false_positive_gender_dropped(video_title: str) -> None:
    """같은 제목에 혼자 계열 낱말이 없으면 영상 제목의 성별 표현은 태그가 되지 않는다(두 편이어도)."""
    rules = load_rules(REAL_RULES_PATH)
    tags = find_self_tags("가짜 채널", "", [video_title, video_title], rules)
    assert [t for t in tags if t.attr == "gender"] == []


@pytest.mark.parametrize(
    ("channel_title", "description", "video_title"),
    [
        ("가짜 채널 · 산에 오르는 여자", "", ""),
        ("가짜 채널", "여자 솔로 캠퍼입니다", ""),
        ("가짜 채널", "", "여자 혼자 바다 앞에서"),
        ("가짜 채널", "", "여자 혼자 하룻밤 I 솔로캠핑"),
        ("가짜 채널", "", "싱글 여성의 혼자 보내는 주말"),
    ],
)
def test_attributes_true_positive_gender_kept(
    channel_title: str, description: str, video_title: str
) -> None:
    """본인이 밝힌 표현(채널 이름 · 소개, 또는 혼자 계열과 함께 있는 영상 제목)은 여성으로 잡는다."""
    rules = load_rules(REAL_RULES_PATH)
    videos = [video_title, video_title] if video_title else []
    tags = find_self_tags(channel_title, description, videos, rules)
    assert ("gender", "female") in _pairs(tags)


def test_attributes_eonni_only_in_title_or_description() -> None:
    """「언니」는 채널 제목 · 소개에서만 인정, 영상 제목에서는 보지 않는다."""
    rules = load_rules(REAL_RULES_PATH)
    assert ("gender", "female") in _pairs(find_self_tags("가짜 채널 언니", "", [], rules))
    assert find_self_tags("가짜 채널", "", ["나의 언니와 산행", "언니 등산기"], rules) == []
