"""채널 지표 순수 함수 (네트워크 없음).

일반 영상 = 쇼츠가 아니고 라이브가 아닌 영상. 쇼츠 판정은 long_ids(긴 영상 재생목록)가 있으면
그 목록으로, 없으면 길이 기준(180초 초과)으로 한다.
"""

from __future__ import annotations

import itertools
import re
from datetime import datetime, timedelta

from pipeline.models import ChannelMetrics, ChannelStats, VideoStats

SHORT_MAX_SEC = 180
SEOUL_OFFSET_HOURS = 9


def _is_regular_type(video: VideoStats, long_ids: list[str] | None) -> bool:
    """라이브 여부와 상관없이 일반 영상 형식(쇼츠 아님)인지 본다."""
    if long_ids is not None:
        return video.video_id in set(long_ids)
    return video.duration_sec > SHORT_MAX_SEC


def _is_regular(video: VideoStats, long_ids: list[str] | None) -> bool:
    """일반 영상인지 본다. 라이브는 항상 뺀다. 지난 방송은 재생목록 기준일 때만 넣는다."""
    if video.is_live:
        return False
    if long_ids is None and video.was_stream:
        return False
    return _is_regular_type(video, long_ids)


def select_regular(videos: list[VideoStats], long_ids: list[str] | None) -> list[VideoStats]:
    """일반 영상만 골라 공개일 내림차순으로 돌려준다. 라이브는 뺀다.

    Args:
        videos: 받은 영상 목록.
        long_ids: 긴 영상 재생목록에 든 영상 id. None 이면 길이 기준.

    Returns:
        일반 영상 목록(최신순).
    """
    regular = [v for v in videos if _is_regular(v, long_ids)]
    return sorted(regular, key=lambda v: v.published_at, reverse=True)


def _parse_iso(text: str) -> datetime:
    """ISO 8601 문자열(끝 Z 허용)을 datetime 으로 바꾼다."""
    return datetime.fromisoformat(text)


def compute_metrics(
    stats: ChannelStats,
    videos: list[VideoStats],
    long_ids: list[str] | None,
    asof: str,
    n: int = 10,
    cutoff: str | None = None,
) -> ChannelMetrics:
    """채널 지표를 계산한다.

    Args:
        stats: 채널 통계(구독자 포함).
        videos: 받은 영상 목록.
        long_ids: 긴 영상 재생목록 id. None 이면 길이 기준.
        asof: 집계 시각 ISO 8601.
        n: 평균에 쓸 최근 일반 영상 수.
        cutoff: 있으면 이 시각 미만에 게시된 영상만 평균 창에 쓴다.

    Returns:
        채널 지표.
    """
    regular = select_regular(videos, long_ids)
    if cutoff is not None:
        # 순위 숫자와 같은 시점: cutoff 이후 게시 영상은 모든 지표에서 뺀다.
        regular = [v for v in regular if v.published_at < cutoff]
    used = regular[:n]

    avg: int | None = round(sum(v.views for v in used) / len(used)) if used else None
    total: int | None = sum(v.views for v in used) if used else None

    efficiency: float | None = None
    if avg is not None and stats.subscribers:
        efficiency = round(avg / stats.subscribers, 3)

    interval: float | None = None
    if len(used) >= 2:
        dates = [_parse_iso(v.published_at) for v in used]
        gaps = [(a - b).total_seconds() / 86400 for a, b in itertools.pairwise(dates)]
        interval = round(sum(gaps) / len(gaps), 1)

    top = max(regular, key=lambda v: v.views) if regular else None
    short_count = sum(
        1 for v in videos if not v.is_live and not v.was_stream and not _is_regular_type(v, long_ids)
    )

    return ChannelMetrics(
        channel_id=stats.channel_id,
        asof=asof,
        avg_views_recent=avg,
        n_used=len(used),
        total_views_recent=total,
        video_ids=[v.video_id for v in used],
        efficiency=efficiency,
        upload_interval_days=interval,
        top_video_id=top.video_id if top else "",
        top_video_views=top.views if top else 0,
        last_upload_at=regular[0].published_at if regular else "",
        long_count=len(regular),
        short_count=short_count,
    )


_TOKEN_SPLIT = re.compile(r"[^0-9a-z가-힣]+")
_SUFFIX_MIN_LEN = 2


def _suffix_hit(lowered_title: str, suffixes: list[str], exclude: set[str]) -> bool:
    """길이 2 이상 토큰이 접미 낱말로 끝나는지 본다. 제외 목록의 토큰(부산 · 재산 등)은 뺀다."""
    if not suffixes:
        return False
    return any(
        len(token) >= _SUFFIX_MIN_LEN
        and token not in exclude
        and any(token.endswith(s) for s in suffixes)
        for token in _TOKEN_SPLIT.split(lowered_title)
    )


def title_matches(
    title: str,
    keywords: list[str],
    suffix_keywords: list[str] | None = None,
    suffix_exclude: list[str] | None = None,
) -> bool:
    """제목 하나가 주제에 맞는지 본다(대소문자 무시).

    keywords 는 부분 문자열로, suffix_keywords 는 토큰이 그 낱말로 끝날 때만 맞는다.
    suffix_exclude 에 든 토큰(부산 · 재산 등)은 접미 낱말로 끝나도 맞지 않는다.

    Args:
        title: 영상 제목.
        keywords: 부분 문자열 키워드.
        suffix_keywords: 토큰 접미 키워드(예: "산" → "설악산").
        suffix_exclude: 접미 판정에서 뺄 토큰 목록.

    Returns:
        맞으면 True.
    """
    low = title.lower()
    lowered = [k.lower() for k in keywords if k]
    suffixes = [s.lower() for s in (suffix_keywords or []) if s]
    exclude = {e.lower() for e in (suffix_exclude or []) if e}
    return any(k in low for k in lowered) or _suffix_hit(low, suffixes, exclude)


def topic_fit(
    titles: list[str],
    keywords: list[str],
    suffix_keywords: list[str] | None = None,
    suffix_exclude: list[str] | None = None,
) -> float:
    """제목 중 적합한 것의 비율(소수 2자리). 규칙은 title_matches 와 같다.

    Args:
        titles: 영상 제목 목록.
        keywords: 부분 문자열 키워드.
        suffix_keywords: 토큰 접미 키워드(예: "산" → "설악산").
        suffix_exclude: 접미 판정에서 뺄 토큰 목록.

    Returns:
        적합 제목 수 ÷ 전체 제목 수. 제목이 없으면 0.0.
    """
    if not titles:
        return 0.0
    hits = sum(1 for t in titles if title_matches(t, keywords, suffix_keywords, suffix_exclude))
    return round(hits / len(titles), 2)


def year_start_utc(now_iso: str) -> str:
    """now 가 속한 서울 연도의 1월 1일 00:00(KST)을 UTC ISO 8601 문자열로 돌려준다.

    서울은 UTC+9 고정이라 전날 15:00 UTC 다. 예: 2026-12-16 → "2025-12-31T15:00:00Z".

    Args:
        now_iso: 기준 시각 ISO 8601(끝 Z 허용).

    Returns:
        "YYYY-12-31T15:00:00Z" 형식 문자열.
    """
    seoul = _parse_iso(now_iso) + timedelta(hours=SEOUL_OFFSET_HOURS)
    start_utc = datetime(seoul.year, 1, 1) - timedelta(hours=SEOUL_OFFSET_HOURS)
    return start_utc.strftime("%Y-%m-%dT%H:%M:%SZ")


def topic_long_count(
    videos: list[VideoStats],
    long_ids: list[str] | None,
    keywords: list[str],
    suffix_keywords: list[str] | None,
    suffix_exclude: list[str] | None,
    compete_keywords: list[str] | None,
    since_utc: str,
) -> int:
    """since_utc 이후 게시된 긴 일반 영상 중 주제에 맞고 경쟁 주제가 없는 영상 수.

    Args:
        videos: 받은 영상 목록.
        long_ids: 긴 영상 재생목록 id. None 이면 길이 기준.
        keywords: 주제 키워드.
        suffix_keywords: 토큰 접미 키워드.
        suffix_exclude: 접미 판정 제외 토큰.
        compete_keywords: 경쟁 주제 키워드(제목에 들면 뺀다, 부분 문자열).
        since_utc: 이 시각(UTC ISO 8601) 이후 게시만 센다.

    Returns:
        해당 영상 수.
    """
    since = _parse_iso(since_utc)
    compete = [c.lower() for c in (compete_keywords or []) if c]
    count = 0
    for v in videos:
        if _parse_iso(v.published_at) < since or not _is_regular(v, long_ids):
            continue
        low = v.title.lower()
        if any(c in low for c in compete):
            continue
        if title_matches(v.title, keywords, suffix_keywords, suffix_exclude):
            count += 1
    return count


def rank(metrics: list[ChannelMetrics]) -> list[ChannelMetrics]:
    """최근 일반 영상 총 조회수(합계) 내림차순으로 순위를 매긴다. None 은 맨 뒤, 같으면 channel_id 오름차순.

    Args:
        metrics: 채널 지표 목록.

    Returns:
        정렬된 새 목록.
    """
    return sorted(
        metrics,
        key=lambda m: (
            m.total_views_recent is None,
            -(m.total_views_recent or 0),
            m.channel_id,
        ),
    )


def close_calls(ranked: list[ChannelMetrics], ratio: float = 0.05) -> list[tuple[str, str]]:
    """이웃한 순위의 평균 차이가 위쪽 값의 ratio 이하인 쌍을 돌려준다.

    Args:
        ranked: rank 로 정렬된 지표 목록.
        ratio: 위쪽 평균 대비 허용 차이 비율.

    Returns:
        (위쪽 channel_id, 아래쪽 channel_id) 쌍 목록. None 이 낀 쌍은 뺀다.
    """
    pairs: list[tuple[str, str]] = []
    for upper, lower in itertools.pairwise(ranked):
        if upper.total_views_recent is None or lower.total_views_recent is None:
            continue
        diff = upper.total_views_recent - lower.total_views_recent
        if diff <= ratio * upper.total_views_recent:
            pairs.append((upper.channel_id, lower.channel_id))
    return pairs
