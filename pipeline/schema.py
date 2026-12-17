"""편 자료 묶음(episode JSON)과 대본(script JSON)의 모양 — 영상 · 사이트 공용 계약.

숫자 · 이름은 전부 코드가 API 자료에서 채운다. LLM 이 쓰는 것은 대본의 설명 글뿐이다(ScriptCard).
"""

from dataclasses import dataclass, field
from typing import Any

EPISODE_SCHEMA = "episode/1"
SCRIPT_SCHEMA = "script/1"


@dataclass(frozen=True)
class VideoRef:
    """영상 한 편의 공개 정보."""

    video_id: str
    title: str
    views: int
    published_at: str  # ISO 8601


@dataclass(frozen=True)
class PublicTag:
    """공개해도 되는 본인 표현 태그(운영자가 거절하지 않은 것)."""

    attr: str
    value: str
    label: str
    evidence: str


@dataclass(frozen=True)
class EpisodeChannel:
    """순위에 든 채널 한 줄. 숫자는 asof 시점 API 값으로 자체 집계한 것."""

    rank: int
    channel_id: str
    title: str
    handle: str  # "@handle", 없으면 ""
    url: str  # https://www.youtube.com/channel/<id>
    subscribers: int | None  # 숨긴 채널은 None
    total_views: int
    video_count: int  # API 의 공개 영상 수(쇼츠 포함)
    long_count: int  # 전체 업로드 중 일반 영상 수
    short_count: int  # 전체 업로드 중 쇼츠 수
    avg_views_recent: int  # 최근 공개 일반 영상 n_used 편 평균 조회수(참고 칸, 순위 기준 아님)
    total_views_recent: int  # 순위 기준: 최근 공개 일반 영상 n_used 편 총 조회수(합계)
    n_used: int
    recent_video_ids: list[str]
    efficiency: float | None  # 평균 ÷ 구독자
    upload_interval_days: float | None
    top_video: VideoRef | None  # 전체 일반 영상 중 조회수 최고
    first_video_at: str  # 가장 오래된 공개 영상(일반 · 쇼츠) 공개일
    channel_created_at: str
    last_upload_at: str  # 가장 최근 공개 일반 영상
    eligible_reason: str  # "operator" | "self_tag"
    attributes: list[PublicTag] = field(default_factory=list)
    close_call_with: list[str] = field(default_factory=list)  # 평균 차이 5% 이내 이웃 channel_id


@dataclass(frozen=True)
class Episode:
    """편 자료 묶음 하나."""

    schema: str  # EPISODE_SCHEMA
    key: str  # "hiking-female"
    title: str
    asof: str  # 집계 시각 ISO 8601 UTC — 영상 · 설명란에 그대로 밝힌다
    criteria: dict[str, str]  # metric · exclude · conditions · source_note
    channels: list[EpisodeChannel]  # 1~10위
    reserve: list[EpisodeChannel] = field(default_factory=list)  # 11위~ (다음 편용)


@dataclass(frozen=True)
class ScriptCard:
    """채널 한 장의 대본. features · body · recommend 만 LLM 이 쓰고 numbers 는 코드가 만든다."""

    channel_id: str
    rank: int
    features: list[str]  # 특징 태그 3개, 각 2~10자
    body: str  # 채널 소개 2~3문장(숫자 없음)
    numbers: str  # 코드가 채운 숫자 문장(낭독용 한국어 수 표기)
    recommend: str  # 추천 한 줄


@dataclass(frozen=True)
class Script:
    """편 하나의 대본."""

    schema: str  # SCRIPT_SCHEMA
    episode_key: str
    asof: str
    intro: str
    cards: list[ScriptCard]  # 10위 → 1위 순서
    outro: str
    criteria_table: list[dict[str, Any]] = field(default_factory=list)  # 아웃트로 뒤 자료표, 10위 → 1위(D51)
