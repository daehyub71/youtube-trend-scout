"""HTTP 예외 감싸기 테스트 (B). 실제 네트워크를 쓰지 않는다 — urlopen 을 가짜로 바꾼다."""

from __future__ import annotations

import http.client
from typing import Self

import pytest

from pipeline.api import youtube as yt
from pipeline.api.youtube import YouTubeApiError, http_fetch

FAKE_KEY = "FAKE-KEY-HTTP-SHOULD-NOT-LEAK"


class _Resp:
    """urlopen 이 돌려주는 객체 흉내."""

    def __init__(self, body: bytes) -> None:
        self._body = body

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> bool:
        return False

    def read(self) -> bytes:
        return self._body


@pytest.mark.parametrize("exc", [TimeoutError("느림"), OSError("끊김"), http.client.HTTPException("이상")])
def test_http_fetch_wraps_network_errors(monkeypatch: pytest.MonkeyPatch, exc: Exception) -> None:
    """시간 초과 · OS · HTTP 프로토콜 오류는 YouTubeApiError(상태 없음)로 바꾸고 키를 넣지 않는다."""

    def fake(*args: object, **kwargs: object) -> _Resp:
        raise exc

    monkeypatch.setattr(yt.urllib.request, "urlopen", fake)
    with pytest.raises(YouTubeApiError) as info:
        http_fetch(f"https://example.invalid/x?key={FAKE_KEY}")
    assert info.value.status is None
    assert type(exc).__name__ in str(info.value)
    assert FAKE_KEY not in str(info.value)


def test_http_fetch_wraps_bad_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """응답이 JSON 이 아니면 YouTubeApiError 로 바꾼다."""
    monkeypatch.setattr(yt.urllib.request, "urlopen", lambda *a, **k: _Resp(b"<html>"))
    with pytest.raises(YouTubeApiError) as info:
        http_fetch("https://example.invalid/x")
    assert info.value.status is None
    assert "JSONDecodeError" in str(info.value)
