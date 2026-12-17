"""사이트 공개 자료 계약 `site/1` — 웹 `web/src/lib/types.ts` 와 같은 모양(PLAN §4-1).

파일: site.json(SiteIndex) · topics/<key>.json(TopicFile) · episodes/<key>.json(EpisodeFile)
· channels/<channel_id>.json(ChannelFile). 저장소 밖 `~/.cache/youtube-trend-scout/site/` 에 쓴다(D31).

수락 전 모드(`config/site.json` 의 ranking_public=false)에서는 RANKING_ONLY_KEYS 가
어떤 파일에도 나오면 안 된다(D25 · D28). 웹은 키가 없으면 그 칸을 그리지 않는다.
"""

from __future__ import annotations

from typing import Literal, NotRequired, TypedDict

SITE_SCHEMA = "site/1"

# 수락 전에는 어디에도 나오면 안 되는 키 — 순위 · 평균 · 점수 · 증가량 · 계산한 주기
RANKING_ONLY_KEYS: frozenset[str] = frozenset(
    {
        "rank",
        "avg_views_recent",
        "total_views_recent",
        "n_used",
        "close_call_with",
        "efficiency",
        "score",
        "growth",
        "delta",
        "upload_interval_days",
    }
)

# 어떤 모드에서도 공개하지 않는 키 — 운영자 확인 여부 · AI 표시(D26 · D30)
NEVER_PUBLIC_KEYS: frozenset[str] = frozenset({"eligible_reason", "eligibility", "inferred", "status"})


class FieldEntry(TypedDict):
    """분야(아웃도어 등)."""

    key: str
    label: str


class TopicEntry(TypedDict):
    """site.json 의 주제 한 줄. status=planned 는 자료 없음(카드에 「준비 중」)."""

    key: str
    label: str
    field: str
    bg: str  # "/topic-bg/<key>.jpg"
    status: Literal["active", "planned"]
    channel_count: int
    asof: str | None


class EpisodeEntry(TypedDict):
    """site.json 의 편 한 줄."""

    key: str
    title: str
    topic: str
    asof: str
    channel_count: int


class SiteIndex(TypedDict):
    """site.json."""

    schema: str  # SITE_SCHEMA
    generated_at: str  # ISO 8601
    asof: str  # 숫자 집계 시각(가장 최근 스냅샷)
    ranking_public: bool
    fields: list[FieldEntry]
    topics: list[TopicEntry]
    episodes: list[EpisodeEntry]


class PublicTag(TypedDict):
    """본인 표현 태그(공개 검사 통과분만)."""

    attr: str
    value: str
    label: str
    evidence: str


class VideoLite(TypedDict):
    """영상 한 편 — 미리보기 그림은 웹이 https://i.ytimg.com/vi/<video_id>/mqdefault.jpg 로 불러온다."""

    video_id: str
    title: str
    published_at: str


class VideoWithViews(VideoLite):
    """조회수가 붙은 영상(유튜브 공개 수치 그대로)."""

    views: int
    is_short: bool


class ChannelSummary(TypedDict):
    """목록 한 줄(주제 · 편 · 홈). 숫자는 유튜브 공개 수치 그대로."""

    channel_id: str
    title: str
    handle: str  # "@handle" 또는 ""
    url: str  # https://www.youtube.com/channel/<id>
    avatar_url: str | None  # 유튜브 서버 그림 주소, 없으면 None(웹은 첫 글자 원)
    blurb: str  # 소개 첫 줄 80자 이내, 연락처 지움
    subscribers: int | None  # 숨긴 채널은 None
    total_views: int
    long_count: int
    short_count: int
    first_video_at: str | None
    last_upload_at: str | None
    latest_video: VideoLite | None
    attributes: list[PublicTag]
    # ── 수락 뒤(ranking_public=true)에만 ──
    rank: NotRequired[int]
    avg_views_recent: NotRequired[int]
    total_views_recent: NotRequired[int]  # 순위 기준(합계), 수락 뒤에만
    n_used: NotRequired[int]
    close_call_with: NotRequired[list[str]]
    upload_interval_days: NotRequired[float]


class TopicFile(TypedDict):
    """topics/<key>.json — 그 주제의 추적 채널 전체(차단 목록 제외, D30)."""

    schema: str
    key: str
    label: str
    field: str
    bg: str
    asof: str
    channels: list[ChannelSummary]  # 수락 전: 이름 가나다순 · 수락 뒤: total_views_recent 내림차순


class EpisodeCriteria(TypedDict):
    """편 선정 기준 문구."""

    metric: str  # 예: "최근 공개 일반 영상 10편 총 조회수"
    exclude: str  # 예: "쇼츠 · 진행 중 라이브 제외, 지난 방송 포함"
    target: str  # 예: "본인이 밝힌 표현 + 운영자 확인"


class EpisodeFile(TypedDict):
    """episodes/<key>.json — 출연 대상 채널만."""

    schema: str
    key: str
    title: str
    topic: str
    asof: str
    criteria: EpisodeCriteria
    channels: list[ChannelSummary]  # 수락 전: 가나다순 · 수락 뒤: rank 순
    reserve: list[ChannelSummary]


class SeriesPoint(TypedDict):
    """매일 스냅샷 한 점(최근 30일 안)."""

    date: str  # YYYY-MM-DD
    subscribers: int | None
    total_views: int


class EpisodeRef(TypedDict):
    """채널이 나온 편."""

    key: str
    title: str
    intro: NotRequired[str]  # 검사 게이트를 통과한 대본 카드의 소개 글(없으면 키 없음)


class ChannelFile(ChannelSummary):
    """channels/<channel_id>.json — 채널 상세."""

    schema: str
    description: str  # 연락처 지움, 1,000자 이내
    topics: list[str]  # 주제 key
    episodes: list[EpisodeRef]
    series: list[SeriesPoint]  # 날짜 오름차순, 최대 30
    recent_videos: list[VideoWithViews]  # 최근 공개 20편(일반 · 쇼츠), 최신 먼저
    popular_videos: list[VideoWithViews]  # 일반 영상 조회수 상위 3


# ── 주간 리포트 자료 (CACHE/reports · 계약 §2) — 숫자 없음(수락 전 모드) ──


class ReportVideo(TypedDict):
    """리포트에 나오는 영상 한 줄(VideoRef)."""

    video_id: str
    title: str  # 원래 제목
    channel_id: str
    channel_title: str
    summary: str  # 한 줄 요약
    url: str  # https://www.youtube.com/watch?v=…


class ReportBuzz(TypedDict):
    """이번 주 화제 글."""

    text: str
    videos: list[ReportVideo]


class ReportCluster(TypedDict):
    """같은 소재 영상 묶음."""

    label: str
    summary: str
    videos: list[ReportVideo]


class ReportNewChannel(TypedDict):
    """이번 주 처음 잡힌 채널."""

    channel_id: str
    title: str
    avatar_url: str


class ReportNaverSignal(TypedDict):
    """네이버 검색어 흐름(최근 12주 점)."""

    source: str
    keyword: str
    points: list[list[str | float]]  # [기간 YYYY-MM-DD, 값]


class ReportNews(TypedDict):
    """언론 기사 한 줄."""

    title: str
    url: str
    source: str
    published: str  # YYYY-MM-DD


class ReportSignals(TypedDict):
    """주제별 외부 신호."""

    naver: ReportNaverSignal | None
    news: list[ReportNews]


class ReportTopic(TypedDict):
    """리포트의 주제 한 칸."""

    key: str
    name: str
    buzz: ReportBuzz | None
    clusters: list[ReportCluster]
    new_channels: list[ReportNewChannel]
    signals: ReportSignals
    growth: None  # 수락 전에는 항상 null


class ReportPeriod(TypedDict):
    """리포트 기간(ISO 주 월~일)."""

    start: str
    end: str


class ReportFile(TypedDict):
    """reports/<week>.json."""

    week: str
    title: str
    published: str
    period: ReportPeriod
    note: str
    topics: list[ReportTopic]


class ReportIndexEntry(TypedDict):
    """reports/index.json 의 한 줄."""

    week: str
    title: str
    published: str
    topics: list[str]


class ReportIndex(TypedDict):
    """reports/index.json (최신 주가 앞)."""

    reports: list[ReportIndexEntry]
