"""본인 표현 태그 찾기 (D26) — 채널이 스스로 밝힌 성별 · 연령대 · 구성 표현만 본다.

AI 추정은 하지 않는다. 채널 제목 · 소개 · 최근 영상 제목에서 config/attributes.json 의
패턴을 찾고, 근거 문구(일치 자리 앞뒤 20자)와 함께 돌려준다.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pipeline.ego.textnum import strip_contacts

EVIDENCE_CONTEXT = 20
SHORT_PATTERN_LEN = 2
PARTICLES = "은는이가의로와과"
_HANGUL_FIRST = "가"
_HANGUL_LAST = "힣"
_SOURCE_ORDER = ("channel_title", "description", "video_title")
ALL_FIELDS = frozenset(_SOURCE_ORDER)
GATE_KEY = "video_title_requires"


@dataclass(frozen=True)
class SelfTag:
    """채널이 스스로 밝힌 표현 한 건.

    Attributes:
        attr: 속성 이름(gender · age · group).
        value: 속성 값(female · 20s · solo …).
        evidence: 일치 자리 앞뒤 20자 근거 문구(연락처 지운 뒤의 글).
        source_field: channel_title · description · video_title 중 하나.
    """

    attr: str
    value: str
    evidence: str
    source_field: str


def load_rules(path: Path) -> dict[str, Any]:
    """본인 표현 규칙 파일을 읽는다.

    Args:
        path: config/attributes.json 경로.

    Returns:
        속성 → 값 → {label, patterns, exclude} 사전.
    """
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def iter_values(values: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    """속성 안의 값 항목만 돌려준다(video_title_requires 같은 속성 설정 키는 건너뛴다).

    Args:
        values: 속성 하나의 사전.

    Yields:
        (값 이름, {label, patterns, exclude} 사전).
    """
    for name, spec in values.items():
        if name != GATE_KEY and isinstance(spec, dict):
            yield name, spec


def _norm_patterns(raw: list[Any]) -> list[tuple[str, frozenset[str]]]:
    """패턴 항목을 (글, 허용 필드) 쌍으로 바꾼다. 문자열은 모든 필드에서 본다."""
    out: list[tuple[str, frozenset[str]]] = []
    for item in raw:
        if isinstance(item, dict):
            fields = frozenset(str(f) for f in item.get("fields", list(ALL_FIELDS)))
            out.append((str(item["text"]), fields))
        else:
            out.append((str(item), ALL_FIELDS))
    return out


def _is_hangul(ch: str) -> bool:
    """한글 음절 한 글자인지 본다."""
    return _HANGUL_FIRST <= ch <= _HANGUL_LAST


def _boundary_ok(text: str, start: int, end: int) -> bool:
    """짧은 패턴의 경계 규칙: 앞이 한글이 아니고, 뒤가 한글이 아니거나 조사로 시작할 때만 맞다."""
    if start > 0 and _is_hangul(text[start - 1]):
        return False
    if end >= len(text):
        return True
    nxt = text[end]
    if not _is_hangul(nxt):
        return True
    return nxt in PARTICLES


def _find_matches(text: str, pattern: str, excludes: list[str]) -> list[tuple[int, int]]:
    """패턴의 일치 자리 가운데 제외 낱말이 덮지 않는 것만 돌려준다."""
    if not pattern:
        return []
    excluded: list[tuple[int, int]] = []
    for word in excludes:
        if not word:
            continue
        for m in re.finditer(re.escape(word), text):
            excluded.append((m.start(), m.end()))
    spans: list[tuple[int, int]] = []
    for m in re.finditer(re.escape(pattern), text):
        start, end = m.start(), m.end()
        if len(pattern) <= SHORT_PATTERN_LEN and not _boundary_ok(text, start, end):
            continue
        if any(es < end and start < ee for es, ee in excluded):
            continue
        spans.append((start, end))
    return spans


def _first_evidence(
    text: str,
    source: str,
    excludes: list[str],
    patterns: list[tuple[str, frozenset[str]]],
) -> str | None:
    """텍스트에서 source 가 허용한 패턴 하나라도 맞으면 첫 일치의 근거 문구를, 아니면 None."""
    for pattern, fields in patterns:
        if source not in fields:
            continue
        spans = _find_matches(text, pattern, excludes)
        if spans:
            start, end = spans[0]
            lo = max(0, start - EVIDENCE_CONTEXT)
            hi = min(len(text), end + EVIDENCE_CONTEXT)
            return text[lo:hi]
    return None


def find_self_tags(
    title: str,
    description: str,
    video_titles: list[str],
    rules: dict[str, Any],
) -> list[SelfTag]:
    """채널 자료에서 본인 표현 태그를 찾는다.

    규칙: 같은 (attr, value) 는 근거 하나(채널 제목 > 소개 > 영상 제목). 영상 제목은 같은
    (attr, value) 가 2편 이상에서 나올 때만 채택. 같은 attr 에서 다른 값이 둘 이상이면 그
    attr 은 모순으로 보고 태그를 내지 않는다(group 은 여러 값 허용).

    Args:
        title: 채널 제목.
        description: 채널 소개 글(연락처는 이 함수가 먼저 지운다).
        video_titles: 최근 영상 제목 목록.
        rules: load_rules 결과.

    Returns:
        태그 목록(속성 · 값 순서는 규칙 사전 순서).
    """
    clean_title = strip_contacts(title)
    clean_desc = strip_contacts(description)
    clean_videos = [strip_contacts(v) for v in video_titles]

    found: list[SelfTag] = []
    for attr, values in rules.items():
        requires = [str(w) for w in values.get(GATE_KEY, [])]
        for value, spec in iter_values(values):
            patterns = _norm_patterns(spec.get("patterns", []))
            excludes = [str(e) for e in spec.get("exclude", [])]
            tag = None
            for source, text in (("channel_title", clean_title), ("description", clean_desc)):
                evidence = _first_evidence(text, source, excludes, patterns)
                if evidence is not None:
                    tag = SelfTag(attr, value, evidence, source)
                    break
            if tag is None:
                hits = [
                    (idx, ev)
                    for idx, text in enumerate(clean_videos)
                    if (not requires or any(w in text for w in requires))
                    and (ev := _first_evidence(text, "video_title", excludes, patterns)) is not None
                ]
                if len(hits) >= 2:
                    tag = SelfTag(attr, value, hits[0][1], "video_title")
            if tag is not None:
                found.append(tag)

    if not found:
        return []
    kept: list[SelfTag] = []
    for attr in rules:
        same = [t for t in found if t.attr == attr]
        if attr == "group":
            kept.extend(same)
            continue
        if len({t.value for t in same}) == 1:
            kept.extend(same)
    return kept
