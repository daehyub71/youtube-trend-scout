"""YouTube Data API v3 클라이언트 (표준 라이브러리 urllib).

호출 전에 쿼터 예산을 먼저 확인한다(quota.py). 테스트에서는 fetch 를 가짜 함수로 바꾼다.
API 키는 URL 쿼리에만 들어가며, 오류 문구에는 상태 코드와 사유만 남긴다.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

from pipeline.api.quota import COST_LIST, COST_SEARCH, QuotaBudget
from pipeline.models import ChannelStats, VideoStats

API_BASE = "https://www.googleapis.com/youtube/v3/"
CERT_PATH = "/etc/ssl/cert.pem"
PAGE_SIZE = 50

# ISO 8601 길이 (PT#H#M#S, 일 단위 포함)
_ISO_DURATION = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?")

Fetch = Callable[[str], dict[str, Any]]


class YouTubeApiError(RuntimeError):
    """YouTube API 호출 실패. 메시지에는 URL · 키를 넣지 않는다."""

    def __init__(self, message: str, status: int | None = None) -> None:
        """오류를 만든다.

        Args:
            message: 키가 없는 오류 설명.
            status: HTTP 상태 코드(네트워크 오류면 None).
        """
        super().__init__(message)
        self.status = status


def http_fetch(url: str) -> dict[str, Any]:
    """URL 을 GET 해서 JSON 을 돌려준다.

    Args:
        url: 요청 URL (API 키 포함). 오류 문구에는 넣지 않는다.

    Returns:
        응답 JSON dict.

    Raises:
        YouTubeApiError: HTTP 또는 네트워크 오류.
    """
    if os.path.exists(CERT_PATH):
        ctx = ssl.create_default_context(cafile=CERT_PATH)
    else:
        ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(url, context=ctx, timeout=30) as resp:
            data: dict[str, Any] = json.loads(resp.read().decode("utf-8"))
            return data
    except urllib.error.HTTPError as err:
        raise YouTubeApiError(f"YouTube API HTTP {err.code}: {err.reason}", status=err.code) from None
    except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException, ValueError) as err:
        # 예외 이름만 남긴다(URL · 키는 넣지 않는다). JSON 오류도 여기로 온다.
        raise YouTubeApiError(f"YouTube API 요청 실패: {type(err).__name__}") from None


def parse_duration(iso: str) -> int:
    """ISO 8601 길이 문자열을 초 단위 정수로 바꾼다.

    Args:
        iso: 예) "PT1H2M3S", "PT45S", "P1DT2H".

    Returns:
        초 단위 길이. 형식이 맞지 않으면 0.
    """
    m = _ISO_DURATION.fullmatch(iso)
    if m is None:
        return 0
    days, hours, minutes, seconds = (int(g) if g else 0 for g in m.groups())
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def _check_uc(channel_id: str) -> str:
    """UC 로 시작하는 채널 id 인지 확인하고 UC 뒤 부분을 돌려준다."""
    if not channel_id.startswith("UC"):
        raise ValueError("채널 id 는 UC 로 시작해야 한다")
    return channel_id[2:]


def long_playlist_id(channel_id: str) -> str:
    """채널의 긴 영상 재생목록 id(UULF…)를 만든다.

    Args:
        channel_id: "UC…" 채널 id.

    Returns:
        "UULF…" 재생목록 id.

    Raises:
        ValueError: UC 로 시작하지 않을 때.
    """
    return "UULF" + _check_uc(channel_id)


def uploads_playlist_id(channel_id: str) -> str:
    """채널의 업로드 재생목록 id(UU…)를 만든다.

    Args:
        channel_id: "UC…" 채널 id.

    Returns:
        "UU…" 재생목록 id.

    Raises:
        ValueError: UC 로 시작하지 않을 때.
    """
    return "UU" + _check_uc(channel_id)


def clean_handle(handle: str) -> str:
    """핸들을 "@…" 형태로 정리한다. "/@…" · URL 인코딩 값을 풀어서 받는다.

    Args:
        handle: "@abc", "/@abc", "/@%EC%B4%88" 등.

    Returns:
        "@" 로 시작하는 핸들 문자열.
    """
    text = urllib.parse.unquote(handle.strip()).removeprefix("/")
    return text if text.startswith("@") else "@" + text


def _channel_stats(item: dict[str, Any]) -> ChannelStats:
    """channels.list 응답 한 건을 ChannelStats 로 바꾼다. 숨긴 구독자는 None."""
    snippet = item.get("snippet", {})
    st = item.get("statistics", {})
    hidden = bool(st.get("hiddenSubscriberCount", False))
    subs = None if hidden or "subscriberCount" not in st else int(st["subscriberCount"])
    return ChannelStats(
        channel_id=item["id"],
        title=snippet.get("title", ""),
        description=snippet.get("description", ""),
        subscribers=subs,
        view_count=int(st.get("viewCount", 0)),
        video_count=int(st.get("videoCount", 0)),
        published_at=snippet.get("publishedAt", ""),
        country=snippet.get("country", ""),
        thumbnail_url=_thumbnail_url(snippet),
    )


def _thumbnail_url(snippet: dict[str, Any]) -> str:
    """채널 그림 주소를 medium → default 순으로 고른다. 없으면 빈 문자열."""
    thumbs = snippet.get("thumbnails", {})
    for size in ("medium", "default"):
        url = thumbs.get(size, {}).get("url", "")
        if url:
            return str(url)
    return ""


def _chunks(items: list[str], size: int = PAGE_SIZE) -> list[list[str]]:
    """목록을 size 개씩 나눈다."""
    return [items[k : k + size] for k in range(0, len(items), size)]


class YouTubeClient:
    """YouTube Data API 호출 묶음. 호출 전에 예산을 쓴다."""

    def __init__(self, api_key: str, budget: QuotaBudget, fetch: Fetch = http_fetch) -> None:
        """클라이언트를 만든다.

        Args:
            api_key: API 키 (값은 출력·로그에 쓰지 않는다).
            budget: 하루 쿼터 예산.
            fetch: URL → JSON 함수. 기본은 http_fetch.
        """
        self._key = api_key
        self._budget = budget
        self._fetch = fetch

    def _get(self, endpoint: str, cost: int, **params: Any) -> dict[str, Any]:
        """예산을 쓴 뒤 엔드포인트를 부른다. None 인 파라미터는 보내지 않는다."""
        self._budget.spend(cost)
        query = {k: v for k, v in params.items() if v is not None}
        query["key"] = self._key
        return self._fetch(API_BASE + endpoint + "?" + urllib.parse.urlencode(query))

    @property
    def budget(self) -> QuotaBudget:
        """이 클라이언트가 쓰는 쿼터 예산(사용량 확인용)."""
        return self._budget

    def fetch_channel_by_handle(self, handle: str) -> ChannelStats | None:
        """핸들로 채널 통계를 찾는다 (channels.list forHandle, 1유닛).

        Args:
            handle: "@abc", "/@abc", URL 인코딩된 "/@%EC%…" 모두 가능.

        Returns:
            채널 통계, 없으면 None.
        """
        data = self._get("channels", COST_LIST, part="snippet,statistics", forHandle=clean_handle(handle))
        items = data.get("items", [])
        if not items:
            return None
        return _channel_stats(items[0])

    def fetch_channels(self, channel_ids: list[str]) -> list[ChannelStats]:
        """채널 통계를 50개씩 받는다 (channels.list, 호출당 1유닛).

        Args:
            channel_ids: 채널 id 목록.

        Returns:
            채널 통계 목록. 숨긴 구독자는 subscribers None.
        """
        out: list[ChannelStats] = []
        for chunk in _chunks(channel_ids):
            data = self._get("channels", COST_LIST, part="snippet,statistics", id=",".join(chunk))
            out.extend(_channel_stats(item) for item in data.get("items", []))
        return out

    def fetch_playlist_video_ids(self, playlist_id: str, max_items: int = 50) -> list[str]:
        """재생목록의 영상 id 를 최신순으로 받는다 (playlistItems.list, 페이지당 1유닛).

        Args:
            playlist_id: 재생목록 id.
            max_items: 받을 최대 개수.

        Returns:
            영상 id 목록. 재생목록이 없으면(404) 빈 목록.
        """
        ids: list[str] = []
        token: str | None = None
        while len(ids) < max_items:
            size = min(PAGE_SIZE, max_items - len(ids))
            try:
                data = self._get(
                    "playlistItems",
                    COST_LIST,
                    part="contentDetails",
                    playlistId=playlist_id,
                    maxResults=size,
                    pageToken=token,
                )
            except YouTubeApiError as err:
                if err.status == 404 and not ids:
                    return []
                raise
            ids.extend(it["contentDetails"]["videoId"] for it in data.get("items", []))
            token = data.get("nextPageToken")
            if not token:
                break
        return ids[:max_items]

    def fetch_all_upload_ids(self, channel_id: str, max_items: int = 2000) -> list[str]:
        """채널 업로드 목록의 영상 id 를 최신순으로 끝까지(상한까지) 받는다.

        Args:
            channel_id: "UC…" 채널 id.
            max_items: 받을 최대 개수. 이 값에 닿으면 더 받지 않는다.

        Returns:
            영상 id 목록. 재생목록이 없으면 빈 목록.
        """
        return self.fetch_playlist_video_ids(uploads_playlist_id(channel_id), max_items)

    def fetch_videos(self, video_ids: list[str]) -> list[VideoStats]:
        """영상 상세를 50개씩 받는다 (videos.list, 호출당 1유닛).

        Args:
            video_ids: 영상 id 목록.

        Returns:
            영상 상세 목록(응답 순서).
        """
        out: list[VideoStats] = []
        for chunk in _chunks(video_ids):
            data = self._get(
                "videos",
                COST_LIST,
                part="snippet,contentDetails,statistics,liveStreamingDetails",
                id=",".join(chunk),
            )
            for item in data.get("items", []):
                snippet = item.get("snippet", {})
                st = item.get("statistics", {})
                is_live = snippet.get("liveBroadcastContent", "none") in ("live", "upcoming")
                was_stream = "liveStreamingDetails" in item
                out.append(
                    VideoStats(
                        video_id=item["id"],
                        channel_id=snippet.get("channelId", ""),
                        title=snippet.get("title", ""),
                        published_at=snippet.get("publishedAt", ""),
                        duration_sec=parse_duration(item.get("contentDetails", {}).get("duration", "")),
                        views=int(st.get("viewCount", 0)),
                        likes=int(st["likeCount"]) if "likeCount" in st else None,
                        comments=int(st["commentCount"]) if "commentCount" in st else None,
                        is_live=is_live,
                        was_stream=was_stream,
                    )
                )
        return out

    def search_recent_video_channels(
        self, query: str, published_after: str, max_results: int = 50
    ) -> list[str]:
        """기간 안의 영상을 검색해 올린 채널 id 목록을 받는다 (search.list, 100유닛).

        Args:
            query: 검색어.
            published_after: 이 시각 이후 올라온 영상만(ISO 8601, …Z).
            max_results: 최대 영상 수(API 상한 50).

        Returns:
            채널 id 목록(중복 없이 검색 순서 유지).
        """
        data = self._get(
            "search",
            COST_SEARCH,
            part="snippet",
            type="video",
            regionCode="KR",
            relevanceLanguage="ko",
            publishedAfter=published_after,
            q=query,
            maxResults=min(max_results, 50),
        )
        out: list[str] = []
        for item in data.get("items", []):
            cid = item.get("snippet", {}).get("channelId")
            if cid and cid not in out:
                out.append(str(cid))
        return out

    def search_video_channels(
        self, query: str, published_after: str | None, max_results: int = 50
    ) -> list[tuple[str, str]]:
        """한국어 영상 검색(search.list, 100유닛)으로 올린 채널을 받는다. 발굴(D67)용.

        조회수는 search.list 에 없으므로 채널 id 와 이름만 돌려준다.

        Args:
            query: 검색어.
            published_after: 이 시각 이후 올라온 영상만(ISO 8601, …Z). None 이면 기간 제한 없음.
            max_results: 최대 영상 수(API 상한 50).

        Returns:
            (채널 id, 채널 이름) 목록. 중복 없이 검색 순서 유지.
        """
        data = self._get(
            "search",
            COST_SEARCH,
            part="snippet",
            type="video",
            order="relevance",
            regionCode="KR",
            relevanceLanguage="ko",
            publishedAfter=published_after,
            q=query,
            maxResults=min(max_results, 50),
        )
        out: list[tuple[str, str]] = []
        seen: set[str] = set()
        for item in data.get("items", []):
            snippet = item.get("snippet", {})
            cid = snippet.get("channelId")
            if cid and cid not in seen:
                seen.add(str(cid))
                out.append((str(cid), str(snippet.get("channelTitle", ""))))
        return out

    def search_channels(self, query: str, max_results: int = 25) -> list[str]:
        """한국어 채널 검색으로 채널 id 목록을 받는다 (search.list, 100유닛).

        Args:
            query: 검색어.
            max_results: 최대 개수(API 상한 50).

        Returns:
            채널 id 목록.
        """
        data = self._get(
            "search",
            COST_SEARCH,
            part="snippet",
            type="channel",
            regionCode="KR",
            relevanceLanguage="ko",
            q=query,
            maxResults=min(max_results, 50),
        )
        return [
            it["id"]["channelId"]
            for it in data.get("items", [])
            if "channelId" in it.get("id", {})
        ]
