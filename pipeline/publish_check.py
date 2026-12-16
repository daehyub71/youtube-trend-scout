"""공개 전 검사 (D26) — 공개하려는 JSON 자료가 출연 확인 · 본인 표현 · 연락처 규칙을 지키는지 본다.

검사 문구에는 채널 ID 와 경로만 넣고, 연락처 값 자체는 넣지 않는다.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pipeline.attributes import iter_values, load_rules
from pipeline.ego.textnum import strip_contacts
from pipeline.review import eligible_channels
from pipeline.site_schema import NEVER_PUBLIC_KEYS, RANKING_ONLY_KEYS
from pipeline.store import Store

PROJECT_ROOT = Path(__file__).resolve().parents[1]
_AI_SOURCE_VALUES = ("ai",)
_AI_KEYS = ("inferred",)


def _rule_labels() -> dict[tuple[str, str], str]:
    """(attr, value) → 한글 라벨 사전. 규칙 파일을 읽는다."""
    rules = load_rules(PROJECT_ROOT / "config" / "attributes.json")
    labels: dict[tuple[str, str], str] = {}
    for attr, values in rules.items():
        for value, spec in iter_values(values):
            labels[(str(attr), str(value))] = str(spec.get("label", value))
    return labels


def public_tags(store: Store, channel_id: str) -> list[dict[str, str]]:
    """공개해도 되는 본인 표현 태그(auto 만)를 돌려준다.

    Args:
        store: 저장소.
        channel_id: 채널 ID.

    Returns:
        attr · value · label · evidence 사전 목록.
    """
    labels = _rule_labels()
    return [
        {
            "attr": t["attr"],
            "value": t["value"],
            "label": labels.get((t["attr"], t["value"]), t["value"]),
            "evidence": t["evidence"],
        }
        for t in store.self_tags(channel_id)
    ]


def check_public(
    data: Any,
    store: Store,
    episode_key: str,
    episodes: dict[str, Any],
    topics: dict[str, Any],
) -> list[str]:
    """공개 자료를 훑어 문제 목록을 돌려준다. 빈 목록이면 통과.

    검사: ① channel_id 가 편의 출연 대상이 아님 ② attributes 가 공개 태그에 없음
    ③ 문자열에 이메일 · 전화번호 · 계좌번호 ④ "source": "ai" 또는 "inferred" 키.

    Args:
        data: 공개하려는 JSON 자료(dict · list · 문자열 등).
        store: 저장소.
        episode_key: 편 이름.
        episodes: 편 사전.
        topics: 주제 사전.

    Returns:
        문제 문구 목록. 문구에는 경로와 채널 ID 만 들어간다.
    """
    eligible = set(eligible_channels(store, episode_key, episodes, topics))
    tag_cache: dict[str, set[tuple[str, str]]] = {}
    problems: list[str] = []

    def allowed_for(cid: str) -> set[tuple[str, str]]:
        if cid not in tag_cache:
            tag_cache[cid] = {(t["attr"], t["value"]) for t in public_tags(store, cid)}
        return tag_cache[cid]

    def walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            for key in _AI_KEYS:
                if key in node:
                    problems.append(f"{path}.{key}: AI 추정 표시가 있다")
            if node.get("source") in _AI_SOURCE_VALUES:
                problems.append(f"{path}.source: AI 추정 표시가 있다")
            cid = node.get("channel_id")
            if isinstance(cid, str) and cid not in eligible:
                problems.append(f"{path}: {cid} 는 편의 출연 대상이 아니다")
            attrs = node.get("attributes")
            if isinstance(cid, str) and isinstance(attrs, list):
                for idx, item in enumerate(attrs):
                    if not isinstance(item, dict):
                        continue
                    pair = (str(item.get("attr", "")), str(item.get("value", "")))
                    if pair not in allowed_for(cid):
                        problems.append(f"{path}.attributes[{idx}]: {cid} 공개 태그에 없는 속성")
            for key, value in node.items():
                walk(value, f"{path}.{key}")
        elif isinstance(node, list):
            for idx, value in enumerate(node):
                walk(value, f"{path}[{idx}]")
        elif isinstance(node, str) and strip_contacts(node) != node:
            problems.append(f"{path}: 연락처 · 계좌번호가 남아 있다")

    walk(data, "$")
    return problems


def check_site(
    files: dict[str, Any],
    store: Store,
    allowed: dict[str, set[str]],
    ranking_public: bool,
) -> list[str]:
    """사이트 출력 전체를 훑어 문제 목록을 돌려준다. 빈 목록이면 통과.

    검사: ① 파일마다 허용된 channel_id 만 나온다 ② attributes 는 공개 태그 안에 있다
    ③ 문자열에 연락처가 없다 ④ inferred 키 · source "ai" 가 없다 ⑤ NEVER_PUBLIC_KEYS 가 없다
    (site.json 주제 줄의 status 는 주제 상태라 예외) ⑥ 수락 전이면 RANKING_ONLY_KEYS 가 없다.

    문구에는 파일 경로와 채널 ID 만 넣고, 연락처 값 자체는 넣지 않는다.

    Args:
        files: 상대 경로 → 공개 자료(JSON 으로 쓸 dict).
        store: 저장소.
        allowed: 상대 경로 → 그 파일에 나와도 되는 channel_id 집합.
        ranking_public: 수락 뒤 모드 여부.

    Returns:
        문제 문구 목록.
    """
    tag_cache: dict[str, set[tuple[str, str]]] = {}
    problems: list[str] = []

    def allowed_tags(cid: str) -> set[tuple[str, str]]:
        if cid not in tag_cache:
            tag_cache[cid] = {(t["attr"], t["value"]) for t in public_tags(store, cid)}
        return tag_cache[cid]

    def walk(node: Any, path: str, file_path: str, allow: set[str], in_topic_row: bool) -> None:
        if isinstance(node, dict):
            for key in node:
                if key in _AI_KEYS:
                    problems.append(f"{path}.{key}: AI 추정 표시가 있다")
                if key in NEVER_PUBLIC_KEYS and not (key == "status" and in_topic_row):
                    problems.append(f"{path}.{key}: 공개하지 않는 키가 있다")
                if not ranking_public and key in RANKING_ONLY_KEYS:
                    problems.append(f"{path}.{key}: 수락 전에는 순위 · 계산 키를 낼 수 없다")
            if node.get("source") in _AI_SOURCE_VALUES:
                problems.append(f"{path}.source: AI 추정 표시가 있다")
            cid = node.get("channel_id")
            if isinstance(cid, str):
                if cid not in allow:
                    problems.append(f"{path}: {file_path} 에 허용되지 않은 채널 {cid}")
                attrs = node.get("attributes")
                if isinstance(attrs, list):
                    for idx, item in enumerate(attrs):
                        if not isinstance(item, dict):
                            continue
                        pair = (str(item.get("attr", "")), str(item.get("value", "")))
                        if pair not in allowed_tags(cid):
                            problems.append(f"{path}.attributes[{idx}]: {cid} 공개 태그에 없는 속성")
            for key, value in node.items():
                topic_list = file_path == "site.json" and key == "topics"
                walk(value, f"{path}.{key}", file_path, allow, topic_list)
        elif isinstance(node, list):
            for idx, value in enumerate(node):
                walk(value, f"{path}[{idx}]", file_path, allow, in_topic_row)
        elif isinstance(node, str) and strip_contacts(node) != node:
            problems.append(f"{path}: 연락처 · 계좌번호가 남아 있다")

    for file_path, data in files.items():
        walk(data, file_path, file_path, allowed.get(file_path, set()), False)
    return problems
