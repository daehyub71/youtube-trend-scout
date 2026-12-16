"""파이프라인 공용 자료 모양(계약). 모듈끼리는 이 모양으로만 주고받는다."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class VideoHit:
    """유튜브 검색 화면에서 읽은 영상 한 칸."""

    video_id: str
    title: str
    channel_name: str
    channel_href: str  # "/@handle" 또는 "/channel/UC..."
    views: int | None  # 화면 표기(3.2만)를 숫자로 바꾼 값, 못 읽으면 None
    age_text: str  # "13시간 전" 같은 화면 표기 그대로
    query: str
    filter_name: str


@dataclass(frozen=True)
class ChannelCard:
    """유튜브 검색 화면(채널 유형)에서 읽은 채널 한 칸."""

    channel_href: str
    name: str
    subscribers: int | None
    query: str


@dataclass(frozen=True)
class ChannelAbout:
    """채널 정보 화면에서 읽은 내용. 소개 글의 연락처는 지운 뒤에만 담는다."""

    channel_id: str  # "UC..."
    title: str
    handle: str  # "@handle", 없으면 ""
    description: str
    subscribers: int | None
    video_count: int | None
    view_count: int | None
    joined: str  # "2017-06-08", 못 읽으면 ""


@dataclass(frozen=True)
class ChannelStats:
    """YouTube Data API channels.list 한 건."""

    channel_id: str
    title: str
    description: str
    subscribers: int | None  # 숨긴 채널은 None
    view_count: int
    video_count: int
    published_at: str  # ISO 8601
    country: str  # 없으면 ""
    thumbnail_url: str = ""  # 채널 그림 주소(medium → default), 없으면 ""


@dataclass(frozen=True)
class VideoStats:
    """YouTube Data API videos.list 한 건."""

    video_id: str
    channel_id: str
    title: str
    published_at: str  # ISO 8601
    duration_sec: int
    views: int
    likes: int | None
    comments: int | None
    is_live: bool  # 진행 중 · 예정 라이브만 (지난 방송 다시보기는 False)
    was_stream: bool = False  # 지난 라이브 방송(다시보기) 여부 — liveStreamingDetails 가 있을 때


@dataclass(frozen=True)
class ChannelMetrics:
    """순위에 쓰는 채널 지표(F6-1). 자체 집계 값이다."""

    channel_id: str
    asof: str  # 집계 시각 ISO 8601
    avg_views_recent: int | None  # 최근 일반 영상 n편 평균 조회수, 일반 영상이 없으면 None
    n_used: int  # 평균에 쓴 편 수(최대 10)
    total_views_recent: int | None = None  # 최근 일반 영상 n편 총 조회수(합계, 순위 기준), 없으면 None
    video_ids: list[str] = field(default_factory=list)  # 평균에 쓴 영상, 최근순
    efficiency: float | None = None  # 평균 조회수 ÷ 구독자
    upload_interval_days: float | None = None  # 평균에 쓴 영상들의 공개 간격 평균
    top_video_id: str = ""  # 받은 일반 영상 중 조회수 최고
    top_video_views: int = 0
    last_upload_at: str = ""
    long_count: int = 0  # 받은 목록 중 일반 영상 수
    short_count: int = 0  # 받은 목록 중 쇼츠 수
