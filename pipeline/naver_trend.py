"""NAVER API HUB 검색어 트렌드 호출 · 묶음 · 응답 정리 (T6-2).

키 값은 로그나 예외 메시지에 넣지 않는다. HTTP 오류는 상태 코드만 남긴다.
응답의 값은 한 호출 안에서 최댓값 100 기준 상대 지수다 — 호출끼리 직접 비교하지 않는다.
"""

from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any, Final

SEARCH_TREND_URL: Final[str] = "https://naverapihub.apigw.ntruss.com/search-trend/v1/search"
CERT_FILE: Final[str] = "/etc/ssl/cert.pem"
TIMEOUT_S: Final[float] = 15.0
MAX_GROUPS: Final[int] = 5
MAX_KEYWORDS: Final[int] = 20

Opener = Callable[[urllib.request.Request, float, ssl.SSLContext], bytes]


class HubApiError(Exception):
    """NAVER API HUB 호출 실패. 상태 코드만 가진다."""

    def __init__(self, status: int) -> None:
        """HTTP 상태 코드를 받는다.

        Args:
            status: HTTP 상태 코드(연결 실패면 0).
        """
        super().__init__(f"NAVER API HUB 실패 (HTTP {status})")
        self.status = status


def _default_opener(req: urllib.request.Request, timeout: float, context: ssl.SSLContext) -> bytes:
    """요청을 실제로 보내고 응답 본문을 돌려준다.

    Args:
        req: 요청 객체.
        timeout: 시간 제한(초).
        context: TLS 설정.

    Returns:
        응답 본문 바이트.
    """
    with urllib.request.urlopen(req, timeout=timeout, context=context) as resp:
        body: bytes = resp.read()
    return body


def search_trend(
    client_id: str,
    client_secret: str,
    start: str,
    end: str,
    groups: list[dict[str, Any]],
    *,
    time_unit: str = "week",
    opener: Opener | None = None,
) -> dict[str, Any]:
    """검색어 트렌드 한 묶음을 호출한다.

    Args:
        client_id: NAVER API HUB 키 ID.
        client_secret: NAVER API HUB 키 시크릿.
        start: 시작 날짜(YYYY-MM-DD).
        end: 끝 날짜(YYYY-MM-DD).
        groups: `[{"groupName": ..., "keywords": [...]}]`. 그룹 최대 5개, 그룹당 검색어 최대 20개.
        time_unit: 집계 단위(`week` 등).
        opener: 요청 함수(테스트에서는 가짜 함수를 넣는다).

    Returns:
        응답 JSON(객체).

    Raises:
        ValueError: 그룹 또는 검색어 개수가 한도를 넘을 때.
        HubApiError: HTTP 오류 또는 연결 실패.
    """
    if len(groups) > MAX_GROUPS:
        raise ValueError(f"검색어 그룹은 최대 {MAX_GROUPS}개다 (입력 {len(groups)}개)")
    for group in groups:
        count = len(group["keywords"])
        if count > MAX_KEYWORDS:
            raise ValueError(f"그룹당 검색어는 최대 {MAX_KEYWORDS}개다 (입력 {count}개)")
    body = {
        "startDate": start,
        "endDate": end,
        "timeUnit": time_unit,
        "keywordGroups": groups,
    }
    req = urllib.request.Request(
        SEARCH_TREND_URL,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        method="POST",
    )
    req.add_header("X-NCP-APIGW-API-KEY-ID", client_id)
    req.add_header("X-NCP-APIGW-API-KEY", client_secret)
    req.add_header("Content-Type", "application/json")
    context = ssl.create_default_context(cafile=CERT_FILE)
    send = opener or _default_opener
    try:
        raw = send(req, TIMEOUT_S, context)
    except urllib.error.HTTPError as exc:
        raise HubApiError(exc.code) from None
    except (urllib.error.URLError, OSError):
        raise HubApiError(0) from None
    data: dict[str, Any] = json.loads(raw.decode("utf-8"))
    return data


def week_window(today: date, weeks: int) -> tuple[str, str]:
    """덜 끝난 주를 뺀 주 단위 기간을 돌려준다.

    끝은 today 직전의 일요일(today 가 일요일이어도 그 전 일요일)이고,
    시작은 끝에서 weeks주 앞의 월요일이다.

    Args:
        today: 기준 날짜.
        weeks: 주 수.

    Returns:
        (시작, 끝) 날짜 문자열 YYYY-MM-DD.
    """
    back = (today.weekday() + 1) % 7 or 7
    end = today - timedelta(days=back)
    start = end - timedelta(days=weeks * 7 - 1)
    return start.isoformat(), end.isoformat()


def make_batches(
    topics: dict[str, list[str]], anchor: str, per_call: int = 4
) -> list[dict[str, list[str]]]:
    """주제 검색어를 호출 묶음으로 나눈다. 모든 묶음에 기준 주제를 넣는다.

    Args:
        topics: 주제 키 → 검색어 목록.
        anchor: 기준 주제 키(예: "hiking").
        per_call: 한 묶음에 넣을 기준 주제 제외 주제 수(그룹 수는 이 값 + 1).

    Returns:
        묶음 목록. 각 묶음은 주제 키 → 검색어 목록 사전.

    Raises:
        ValueError: 기준 주제가 없거나 per_call 이 범위를 벗어날 때.
    """
    if anchor not in topics:
        raise ValueError(f"기준 주제가 없다: {anchor}")
    if not 1 <= per_call <= MAX_GROUPS - 1:
        raise ValueError(f"묶음당 주제 수는 1~{MAX_GROUPS - 1} 이어야 한다")
    others = [key for key in topics if key != anchor]
    if not others:
        return [{anchor: list(topics[anchor])}]
    batches: list[dict[str, list[str]]] = []
    for start in range(0, len(others), per_call):
        batch: dict[str, list[str]] = {anchor: list(topics[anchor])}
        for key in others[start : start + per_call]:
            batch[key] = list(topics[key])
        batches.append(batch)
    return batches


def batch_groups(batch: dict[str, list[str]]) -> list[dict[str, Any]]:
    """묶음 사전을 search_trend 의 keywordGroups 모양으로 바꾼다.

    Args:
        batch: 주제 키 → 검색어 목록.

    Returns:
        `[{"groupName": 키, "keywords": [...]}]` 목록.
    """
    return [{"groupName": key, "keywords": list(words)} for key, words in batch.items()]


def _week_index(response: dict[str, Any]) -> tuple[date, int] | None:
    """응답의 시작일과 주 수를 구한다. 주 단위가 아니거나 날짜가 없으면 None.

    Args:
        response: search_trend 응답.

    Returns:
        (시작일, 주 수). 시작일부터 끝일까지 7일 간격 주의 개수.
    """
    start_raw = response.get("startDate")
    end_raw = response.get("endDate")
    if not isinstance(start_raw, str) or not isinstance(end_raw, str):
        return None
    if response.get("timeUnit", "week") != "week":
        return None
    try:
        start = date.fromisoformat(start_raw)
        end = date.fromisoformat(end_raw)
    except ValueError:
        return None
    if end < start:
        return None
    return start, (end - start).days // 7 + 1


def series_by_topic(response: dict[str, Any]) -> dict[str, list[float]]:
    """응답에서 주제(title)별 값 목록을 뽑는다. 검색이 0인 주는 0.0 으로 채운다.

    네이버는 검색이 0인 주를 data 에서 뺀다. 응답의 startDate · endDate · timeUnit("week")
    으로 주 목록을 만들어 모든 주제가 같은 길이가 되게 한다. 날짜가 없으면 있는 값만 쓴다.

    Args:
        response: search_trend 응답.

    Returns:
        주제 키 → 값 목록(오래된 주부터).
    """
    index = _week_index(response)
    out: dict[str, list[float]] = {}
    for result in response.get("results", []):
        title = str(result.get("title", ""))
        points = result.get("data", [])
        if index is None:
            out[title] = [float(point["ratio"]) for point in points]
            continue
        start, weeks = index
        values = [0.0] * weeks
        for point in points:
            try:
                offset = (date.fromisoformat(str(point["period"])) - start).days // 7
            except (KeyError, ValueError):
                continue
            if 0 <= offset < weeks:
                values[offset] = float(point["ratio"])
        out[title] = values
    return out
