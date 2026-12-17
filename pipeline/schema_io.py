"""편 자료 · 대본 JSON 의 읽기 · 쓰기 · 검사 (T3-1).

모양은 pipeline/schema.py 가 정한다(계약, 고치지 않는다). 여기서는 dict 로 바꾸고,
dict 에서 복원하고, 공개 전 규칙을 검사한다.
"""

from __future__ import annotations

import dataclasses
import itertools
import re
from typing import Any

from pipeline.schema import (
    EPISODE_SCHEMA,
    Episode,
    EpisodeChannel,
    PublicTag,
    Script,
    ScriptCard,
    VideoRef,
)

MAX_CHANNELS = 10
MAX_USED = 10
_CHANNEL_ID = re.compile(r"^UC[0-9A-Za-z_-]{22}$")
_ASOF = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def episode_to_dict(ep: Episode) -> dict[str, Any]:
    """편 자료를 JSON 으로 쓸 수 있는 dict 로 바꾼다.

    Args:
        ep: 편 자료.

    Returns:
        중첩 dataclass 까지 모두 dict · list 로 바뀐 사전.
    """
    data: dict[str, Any] = dataclasses.asdict(ep)
    return data


def _video_ref(raw: dict[str, Any] | None) -> VideoRef | None:
    """dict 를 VideoRef 로 바꾼다. None 이면 None."""
    if raw is None:
        return None
    return VideoRef(
        video_id=str(raw["video_id"]),
        title=str(raw["title"]),
        views=int(raw["views"]),
        published_at=str(raw["published_at"]),
    )


def _channel_from_dict(raw: dict[str, Any]) -> EpisodeChannel:
    """dict 를 EpisodeChannel 로 바꾼다(중첩 VideoRef · PublicTag 포함).

    옛 자료(총 조회수 칸 이전)에는 ``total_views_recent`` 가 없다. 그때는
    ``avg_views_recent * n_used`` 로 채운다. 평균을 반올림한 값에 편수를 곱한 근사치이므로
    정확한 합계가 아니다. 정확한 값은 ``python -m pipeline.episode fill-total`` 로 저장소에서 다시 채운다.
    """
    fields = {k: v for k, v in raw.items() if k not in ("top_video", "attributes")}
    if "total_views_recent" not in fields:
        fields["total_views_recent"] = int(raw["avg_views_recent"]) * int(raw["n_used"])
    return EpisodeChannel(
        **fields,
        top_video=_video_ref(raw.get("top_video")),
        attributes=[PublicTag(**a) for a in raw.get("attributes", [])],
    )


def episode_from_dict(d: dict[str, Any]) -> Episode:
    """episode_to_dict 가 만든 dict 를 편 자료로 되돌린다.

    Args:
        d: 편 자료 사전.

    Returns:
        편 자료.
    """
    return Episode(
        schema=str(d["schema"]),
        key=str(d["key"]),
        title=str(d["title"]),
        asof=str(d["asof"]),
        criteria={str(k): str(v) for k, v in d["criteria"].items()},
        channels=[_channel_from_dict(c) for c in d["channels"]],
        reserve=[_channel_from_dict(c) for c in d.get("reserve", [])],
    )


def script_to_dict(script: Script) -> dict[str, Any]:
    """대본을 JSON 으로 쓸 수 있는 dict 로 바꾼다.

    Args:
        script: 대본.

    Returns:
        중첩 dataclass 까지 바뀐 사전.
    """
    data: dict[str, Any] = dataclasses.asdict(script)
    return data


def script_from_dict(d: dict[str, Any]) -> Script:
    """script_to_dict 가 만든 dict 를 대본으로 되돌린다.

    Args:
        d: 대본 사전.

    Returns:
        대본.
    """
    cards = [
        ScriptCard(
            channel_id=str(c["channel_id"]),
            rank=int(c["rank"]),
            features=[str(f) for f in c["features"]],
            body=str(c["body"]),
            numbers=str(c["numbers"]),
            recommend=str(c["recommend"]),
        )
        for c in d["cards"]
    ]
    return Script(
        schema=str(d["schema"]),
        episode_key=str(d["episode_key"]),
        asof=str(d["asof"]),
        intro=str(d["intro"]),
        cards=cards,
        outro=str(d["outro"]),
        criteria_table=[dict(row) for row in d.get("criteria_table", [])],
    )


def validate_episode(ep: Episode) -> list[str]:
    """편 자료가 계약 규칙을 지키는지 본다. 빈 목록이면 통과.

    검사: schema 값 · 채널 10개 이하 · rank 가 1부터 연속(순위 + 예비) · channel_id 형식 ·
    총 조회수 내림차순 · n_used 1~10 · recent_video_ids 길이 == n_used · 채널 중복 · asof 형식.

    Args:
        ep: 편 자료.

    Returns:
        문제 문구 목록.
    """
    problems: list[str] = []
    if ep.schema != EPISODE_SCHEMA:
        problems.append(f"schema 값이 {EPISODE_SCHEMA} 가 아니다: {ep.schema}")
    if len(ep.channels) > MAX_CHANNELS:
        problems.append(f"channels 는 {MAX_CHANNELS}개 이하여야 한다: {len(ep.channels)}")
    if not _ASOF.match(ep.asof):
        problems.append(f"asof 형식이 ISO UTC(…Z)가 아니다: {ep.asof}")

    everyone = list(ep.channels) + list(ep.reserve)
    for idx, ch in enumerate(everyone, start=1):
        if ch.rank != idx:
            problems.append(f"rank 가 1부터 연속이 아니다: 자리 {idx} 에 rank {ch.rank}")
            break
    seen: set[str] = set()
    for ch in everyone:
        if not _CHANNEL_ID.match(ch.channel_id):
            problems.append(f"channel_id 형식이 아니다: {ch.channel_id}")
        if ch.channel_id in seen:
            problems.append(f"채널 중복: {ch.channel_id}")
        seen.add(ch.channel_id)
        if not 1 <= ch.n_used <= MAX_USED:
            problems.append(f"n_used 는 1~{MAX_USED}여야 한다: {ch.channel_id} = {ch.n_used}")
        if len(ch.recent_video_ids) != ch.n_used:
            problems.append(
                f"recent_video_ids 길이가 n_used 와 다르다: {ch.channel_id} "
                f"({len(ch.recent_video_ids)} != {ch.n_used})"
            )
    for upper, lower in itertools.pairwise(everyone):
        if lower.total_views_recent > upper.total_views_recent:
            problems.append(
                f"총 조회수가 내림차순이 아니다: {upper.channel_id} < {lower.channel_id}"
            )
    return problems
