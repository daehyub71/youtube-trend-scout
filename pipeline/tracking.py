"""추적 졸업 규칙 (T8-3, SPEC F21). 순수 함수 · 설정 · 보호 목록 읽기만 한다.

졸업한 채널은 일일 스냅샷 대상에서 빠진다(저장소 표는 지우지 않는다). 규칙 순서:
1. 마지막 업로드가 stale_days 를 넘김 → "stale"
2. 운영자 제외(operator_excluded)는 바로, 그 밖의 제외 사유는 excluded_grace_days 가 지나면 → "excluded"
3. 그래도 상한(cap)을 넘으면 평균 조회수가 낮은 순 → "over_cap" (값 없음이 가장 낮다)
보호 목록(에피소드 TOP10 · 예비)의 채널은 어떤 규칙으로도 졸업하지 않는다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

DEFAULT_CAP = 200
DEFAULT_STALE_DAYS = 120
DEFAULT_EXCLUDED_GRACE_DAYS = 14
IMMEDIATE_REASON = "operator_excluded"


@dataclass(frozen=True)
class TrackInfo:
    """졸업 판정에 쓰는 채널 한 건의 자료.

    Attributes:
        channel_id: 채널 ID.
        last_upload_at: 마지막 업로드 시각 ISO 8601. 모르면 None.
        avg_views_recent: 최근 일반 영상 평균 조회수. 모르면 None.
        excluded_reason: 순위에서 빠진 사유(operator_excluded · low_fit · other_topic). 없으면 None.
        excluded_since: 그 사유가 처음 표시된 시각 ISO 8601. 없으면 None.
    """

    channel_id: str
    last_upload_at: str | None
    avg_views_recent: float | None
    excluded_reason: str | None
    excluded_since: str | None


@dataclass(frozen=True)
class TrackingConfig:
    """추적 설정(config/tracking.json).

    Attributes:
        cap_per_topic: 주제당 추적 상한.
        stale_days: 업로드가 이 날 수보다 오래되면 졸업.
        excluded_grace_days: 운영자 제외 외 사유의 유예 일수.
    """

    cap_per_topic: int
    stale_days: int
    excluded_grace_days: int


def _days_between(earlier: str, later: str) -> float:
    """두 ISO 8601 시각 사이의 일수(later - earlier)를 돌려준다."""
    return (datetime.fromisoformat(later) - datetime.fromisoformat(earlier)).total_seconds() / 86400


def select_graduations(
    infos: list[TrackInfo],
    *,
    now: str,
    cap: int,
    stale_days: int,
    excluded_grace_days: int,
    protected: set[str],
) -> dict[str, str]:
    """추적을 그만둘 채널과 사유를 고른다. 같은 입력이면 같은 결과를 낸다.

    Args:
        infos: 주제에 연결된 채널의 판정 자료.
        now: 현재 시각 ISO 8601.
        cap: 주제당 추적 상한. 앞 두 규칙 뒤에도 이보다 많이 남으면 낮은 순으로 뺀다.
        stale_days: 업로드 공백 상한(일).
        excluded_grace_days: 운영자 제외 외 사유의 유예(일).
        protected: 졸업시키지 않을 channel_id 집합.

    Returns:
        channel_id → 사유("stale" · "excluded" · "over_cap") 사전.
    """
    result: dict[str, str] = {}
    for info in sorted(infos, key=lambda i: i.channel_id):
        if info.channel_id in protected:
            continue
        if info.last_upload_at is not None and _days_between(info.last_upload_at, now) > stale_days:
            result[info.channel_id] = "stale"
            continue
        if info.excluded_reason is None or info.excluded_since is None:
            continue
        if info.excluded_reason == IMMEDIATE_REASON or (
            _days_between(info.excluded_since, now) >= excluded_grace_days
        ):
            result[info.channel_id] = "excluded"

    remaining = [i for i in infos if i.channel_id not in result]
    overflow = len(remaining) - cap
    if overflow > 0:
        candidates = sorted(
            (i for i in remaining if i.channel_id not in protected),
            key=lambda i: (
                0 if i.avg_views_recent is None else 1,
                0.0 if i.avg_views_recent is None else i.avg_views_recent,
                i.channel_id,
            ),
        )
        for info in candidates[:overflow]:
            result[info.channel_id] = "over_cap"
    return result


def load_config(path: Path) -> TrackingConfig:
    """추적 설정을 읽는다. 파일이 없으면 기본값을 쓴다.

    Args:
        path: config/tracking.json 경로.

    Returns:
        추적 설정.
    """
    if not path.is_file():
        return TrackingConfig(DEFAULT_CAP, DEFAULT_STALE_DAYS, DEFAULT_EXCLUDED_GRACE_DAYS)
    data = json.loads(path.read_text(encoding="utf-8"))
    return TrackingConfig(
        cap_per_topic=int(data.get("cap_per_topic", DEFAULT_CAP)),
        stale_days=int(data.get("stale_days", DEFAULT_STALE_DAYS)),
        excluded_grace_days=int(data.get("excluded_grace_days", DEFAULT_EXCLUDED_GRACE_DAYS)),
    )


def load_protected(episodes_root: Path) -> set[str]:
    """에피소드 자료(폴더/episode.json)의 TOP10 · 예비 채널 ID 를 모은다.

    Args:
        episodes_root: ``cache_dir()/episodes`` 폴더. 없으면 빈 집합.

    Returns:
        보호할 channel_id 집합.
    """
    protected: set[str] = set()
    if not episodes_root.is_dir():
        return protected
    for path in episodes_root.glob("*/episode.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        for row in list(data.get("channels", [])) + list(data.get("reserve", [])):
            protected.add(str(row["channel_id"]))
    return protected
