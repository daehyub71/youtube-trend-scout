"""pipeline.review_server 테스트 — 로컬 확인 화면의 조회 · 저장 · POST 보호.

가짜 자료만 쓴다(가짜 채널 ID · 가짜 제목). 서버는 포트 0 으로 스레드에 띄우고 닫는다.
"""

from __future__ import annotations

import json
import pathlib
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from http.server import ThreadingHTTPServer
from typing import Any

import pytest

from pipeline import review_server
from pipeline.attributes import SelfTag
from pipeline.models import ChannelMetrics, ChannelStats, VideoStats
from pipeline.review_server import make_server
from pipeline.store import Store

CH_A = "UCfakeAAAAAAAAAAAAAAAAAA"
ASOF = "2026-12-10T00:00:00Z"
NOW = "2026-12-10T01:00:00Z"
EPISODE_KEY = "hiking-longform"
HEADERS_OK = {"Content-Type": "application/json", "X-YTS-Review": "1"}


@pytest.fixture
def store_path(tmp_path: pathlib.Path) -> pathlib.Path:
    """가짜 채널 한 개(등산 주제 · 지표 · 여성 본인 표현 태그)가 든 저장소 경로."""
    path = tmp_path / "review.sqlite"
    with Store(path) as store:
        store.upsert_channel(CH_A, "가짜 등산 브이로그", "", "", "api", NOW)
        store.link_topic(CH_A, "hiking", "가짜 검색어", NOW)
        store.add_channel_snapshot(
            ChannelStats(CH_A, "가짜 등산 브이로그", "", 5000, 100000, 50, "2020-01-01T00:00:00Z", ""),
            ASOF,
        )
        store.save_metrics(
            ChannelMetrics(
                channel_id=CH_A,
                asof=ASOF,
                avg_views_recent=1234,
                n_used=5,
                last_upload_at="2026-12-08T00:00:00Z",
            )
        )
        videos = [
            VideoStats(f"fakev{i}", CH_A, f"등산 브이로그 {i}", "2026-12-08T00:00:00Z",
                       600, 1234, 1, None, False)
            for i in range(3)
        ]
        store.add_video_snapshots(videos, ASOF)
        store.replace_self_tags(
            CH_A,
            [SelfTag("gender", "female", "가짜 근거 여자 등산", "channel_title")],
            NOW,
        )
    return path


FIXTURE_EPISODES = {
    EPISODE_KEY: {
        "topic": "hiking",
        "title": "가짜 편",
        "conditions": {"gender": "female"},
        "conditions_text": "가짜 조건",
        "active_days": 90,
    }
}


@pytest.fixture
def server(store_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[ThreadingHTTPServer]:
    """포트 0 으로 띄운 확인 화면 서버. 끝나면 닫는다. 편 설정은 성별 조건이 있는 가짜 편을 쓴다."""
    real_read = review_server._read_config

    def fake_read(name: str) -> dict[str, Any]:
        """episodes.json 만 가짜 편으로 바꾼다."""
        return FIXTURE_EPISODES if name == "episodes.json" else real_read(name)

    monkeypatch.setattr(review_server, "_read_config", fake_read)
    srv = make_server(store_path, port=0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()
    srv.server_close()
    thread.join(timeout=5)


def _base(srv: ThreadingHTTPServer) -> str:
    """서버 기본 주소."""
    return f"http://127.0.0.1:{srv.server_address[1]}"


def _request(
    srv: ThreadingHTTPServer,
    method: str,
    path: str,
    body: Any = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    """요청을 보내고 (상태, 헤더, 본문)을 돌려준다. 4xx · 5xx 도 값으로 돌려준다."""
    data = None if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
    req = urllib.request.Request(_base(srv) + path, data=data, method=method)
    for key, value in (headers or {}).items():
        req.add_header(key, value)
    try:
        with urllib.request.urlopen(req, timeout=5) as res:
            return res.status, dict(res.headers.items()), res.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers.items()), exc.read()


def _post(srv: ThreadingHTTPServer, path: str, body: Any) -> tuple[int, Any]:
    """정상 헤더로 POST 하고 (상태, JSON)을 돌려준다."""
    status, _, raw = _request(srv, "POST", path, body, HEADERS_OK)
    return status, json.loads(raw)


def test_review_server_index_serves_html_with_headers(server: ThreadingHTTPServer) -> None:
    """GET / 는 화면을 주고 보안 헤더를 단다."""
    status, headers, raw = _request(server, "GET", "/")
    assert status == 200
    assert "출연 확인" in raw.decode("utf-8")
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Cache-Control"] == "no-store"
    assert "default-src 'self'" in headers["Content-Security-Policy"]


def test_review_server_episodes_lists_keys(server: ThreadingHTTPServer) -> None:
    """GET /api/episodes 는 편의 key · title 목록을 준다."""
    status, _, raw = _request(server, "GET", "/api/episodes")
    assert status == 200
    episodes = json.loads(raw)["episodes"]
    assert any(e["key"] == EPISODE_KEY and e["title"] for e in episodes)


def test_review_server_queue_shape(server: ThreadingHTTPServer) -> None:
    """GET /api/queue 는 줄 목록 · 상태별 개수 · 속성 이름을 준다."""
    status, _, raw = _request(server, "GET", f"/api/queue?episode={EPISODE_KEY}")
    assert status == 200
    data = json.loads(raw)
    assert data["episode"] == EPISODE_KEY
    row = next(r for r in data["rows"] if r["channel_id"] == CH_A)
    assert row["status"] == "target"
    assert row["reason"] == "self_tag"
    assert row["channel_url"].endswith(CH_A)
    assert set(data["counts"]) == {"target", "skip", "unconfirmed"}
    assert data["labels"]["gender"]["female"] == "여성"


def test_review_server_queue_unknown_episode_400(server: ThreadingHTTPServer) -> None:
    """알 수 없는 편은 400."""
    status, _, _ = _request(server, "GET", "/api/queue?episode=nope")
    assert status == 400


def test_review_server_unknown_path_404(server: ThreadingHTTPServer) -> None:
    """없는 주소는 404."""
    status, _, _ = _request(server, "GET", "/nothing")
    assert status == 404


def test_review_server_decision_target_then_clear(server: ThreadingHTTPServer) -> None:
    """target 결정은 운영자 사유로 남고, clear 로 자동 판단에 돌아간다."""
    status, data = _post(
        server,
        "/api/decision",
        {"episode": EPISODE_KEY, "channel_id": CH_A, "status": "skip", "note": "가짜 메모"},
    )
    assert status == 200
    assert data["row"]["status"] == "skip"
    assert data["row"]["reason"] == "operator"

    status, data = _post(
        server,
        "/api/decision",
        {"episode": EPISODE_KEY, "channel_id": CH_A, "status": "target", "note": ""},
    )
    assert status == 200
    assert data["row"]["status"] == "target"
    assert data["row"]["reason"] == "operator"

    status, data = _post(
        server,
        "/api/decision",
        {"episode": EPISODE_KEY, "channel_id": CH_A, "status": "clear", "note": ""},
    )
    assert status == 200
    assert data["row"]["reason"] == "self_tag"


def test_review_server_tag_rejected_and_restored(server: ThreadingHTTPServer) -> None:
    """태그 거절은 rejected 로 남고 그 편 줄의 상태를 바꾼다. auto 로 되살린다."""
    status, data = _post(
        server,
        "/api/tag",
        {"channel_id": CH_A, "attr": "gender", "value": "female",
         "status": "rejected", "episode": EPISODE_KEY},
    )
    assert status == 200
    tag = next(t for t in data["row"]["tags"] if t["value"] == "female")
    assert tag["status"] == "rejected"
    assert data["row"]["status"] == "unconfirmed"

    status, data = _post(
        server,
        "/api/tag",
        {"channel_id": CH_A, "attr": "gender", "value": "female", "status": "auto"},
    )
    assert status == 200
    assert data["row"] is None
    assert any(t["status"] == "auto" for t in data["tags"])


def test_review_server_post_without_header_403(server: ThreadingHTTPServer) -> None:
    """X-YTS-Review 헤더가 없으면 403."""
    status, _, _ = _request(
        server, "POST", "/api/decision",
        {"episode": EPISODE_KEY, "channel_id": CH_A, "status": "skip"},
        {"Content-Type": "application/json"},
    )
    assert status == 403


def test_review_server_post_bad_origin_403(server: ThreadingHTTPServer) -> None:
    """다른 출처(Origin)에서 온 POST 는 403."""
    headers = dict(HEADERS_OK, Origin="http://evil.example")
    status, _, _ = _request(
        server, "POST", "/api/decision",
        {"episode": EPISODE_KEY, "channel_id": CH_A, "status": "skip"}, headers,
    )
    assert status == 403


def test_review_server_post_good_origin_passes(server: ThreadingHTTPServer) -> None:
    """같은 서버 출처(127.0.0.1:포트)는 통과한다."""
    port = server.server_address[1]
    headers = dict(HEADERS_OK, Origin=f"http://127.0.0.1:{port}")
    status, _, _ = _request(
        server, "POST", "/api/decision",
        {"episode": EPISODE_KEY, "channel_id": CH_A, "status": "skip"}, headers,
    )
    assert status == 200


def test_review_server_forged_host_403(server: ThreadingHTTPServer) -> None:
    """Host 헤더가 로컬 이름이 아니면(DNS 재결합) 조회도 403."""
    status, _, _ = _request(server, "GET", "/api/episodes", None, {"Host": "evil.example"})
    assert status == 403


def test_review_server_bad_channel_id_400(server: ThreadingHTTPServer) -> None:
    """채널 ID 모양이 아니면 400."""
    status, _, _ = _request(
        server, "POST", "/api/decision",
        {"episode": EPISODE_KEY, "channel_id": "UCbad", "status": "skip"}, HEADERS_OK,
    )
    assert status == 400


def test_review_server_unknown_episode_400(server: ThreadingHTTPServer) -> None:
    """episodes.json 에 없는 편 키는 400."""
    status, _, _ = _request(
        server, "POST", "/api/decision",
        {"episode": "nope", "channel_id": CH_A, "status": "skip"}, HEADERS_OK,
    )
    assert status == 400


def test_review_server_unknown_channel_400(server: ThreadingHTTPServer) -> None:
    """저장소에 없는 (모양만 맞는) 채널 ID 는 400."""
    status, _, _ = _request(
        server, "POST", "/api/decision",
        {"episode": EPISODE_KEY, "channel_id": "UCfakeZZZZZZZZZZZZZZZZZZ", "status": "skip"},
        HEADERS_OK,
    )
    assert status == 400


def test_review_server_bad_tag_attr_400(server: ThreadingHTTPServer) -> None:
    """속성 이름이 허용 모양이 아니면 400."""
    status, _, _ = _request(
        server, "POST", "/api/tag",
        {"channel_id": CH_A, "attr": "<b>", "value": "female", "status": "rejected"},
        HEADERS_OK,
    )
    assert status == 400


def test_review_server_large_body_413(server: ThreadingHTTPServer) -> None:
    """64KB 를 넘는 본문은 413."""
    big = b'{"episode": "' + b"a" * (70 * 1024) + b'"}'
    status, _, _ = _request(server, "POST", "/api/decision", big, HEADERS_OK)
    assert status == 413


def test_review_server_wrong_content_type_400(server: ThreadingHTTPServer) -> None:
    """Content-Type 이 application/json 이 아니면 400."""
    status, _, _ = _request(
        server, "POST", "/api/decision",
        {"episode": EPISODE_KEY, "channel_id": CH_A, "status": "skip"},
        {"Content-Type": "text/plain", "X-YTS-Review": "1"},
    )
    assert status == 400


def test_review_server_rejects_non_local_host(store_path: pathlib.Path) -> None:
    """0.0.0.0 같은 바깥 주소에는 열지 않는다."""
    with pytest.raises(ValueError):
        make_server(store_path, host="0.0.0.0", port=0)


def test_review_server_index_avoids_innerhtml() -> None:
    """화면은 자료를 innerHTML 로 넣지 않는다(textContent 만)."""
    root = pathlib.Path(__file__).resolve().parents[1]
    html = (root / "review" / "index.html").read_text(encoding="utf-8")
    assert "innerHTML" not in html
    assert "textContent" in html
    assert "<script" in html
