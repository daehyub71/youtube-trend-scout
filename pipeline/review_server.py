"""출연 확인 로컬 화면 서버 (D26) — 이 맥에서만 여는 운영자 확인 도구.

표준 라이브러리 http.server 만 쓴다. 127.0.0.1 · localhost · ::1 에만 묶어 밖에 열지 않는다.
POST 는 Host · 헤더 · Origin · 본문 크기를 검사한 뒤에만 저장소를 바꾼다.
요청마다 저장소를 열고 닫는다.
"""

from __future__ import annotations

import argparse
import json
import re
import socket
import socketserver
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from pipeline.review import PROJECT_ROOT, review_queue
from pipeline.store import Store

DEFAULT_PORT = 8770
ALLOWED_HOSTS = ("127.0.0.1", "localhost", "::1")
MAX_BODY_BYTES = 64 * 1024
MAX_NOTE_CHARS = 200
CHANNEL_ID_RE = re.compile(r"^UC[0-9A-Za-z_-]{22}$")
ATTR_RE = re.compile(r"^[A-Za-z0-9_]{1,30}$")
DECISION_STATUSES = ("target", "skip", "clear")
TAG_STATUSES = ("auto", "rejected")
REVIEW_HEADER = "X-YTS-Review"
INDEX_PATH = PROJECT_ROOT / "review" / "index.html"
CONFIG_DIR = PROJECT_ROOT / "config"
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
    "script-src 'self' 'unsafe-inline'"
)


def _read_config(name: str) -> dict[str, Any]:
    """config 폴더의 JSON 을 요청마다 읽는다."""
    data: dict[str, Any] = json.loads((CONFIG_DIR / name).read_text(encoding="utf-8"))
    return data


def _attr_labels() -> dict[str, dict[str, str]]:
    """속성 값의 화면 이름(attr → value → label)을 config/attributes.json 에서 만든다."""
    labels: dict[str, dict[str, str]] = {}
    for attr, values in _read_config("attributes.json").items():
        if not isinstance(values, dict):
            continue
        labels[attr] = {
            value: str(spec.get("label", value))
            for value, spec in values.items()
            if isinstance(spec, dict)
        }
    return labels


def _now() -> str:
    """현재 시각을 UTC ISO 8601 문자열로 돌려준다."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class _ReviewHTTPServer(ThreadingHTTPServer):
    """저장소 경로 · 실제 포트를 달고 다니는 서버. 서버 이름 조회(getfqdn)를 건너뛴다."""

    daemon_threads = True
    store_path: Path | None = None
    review_port: int = 0

    def server_bind(self) -> None:
        """주소에 묶고, 이름 역조회 없이 포트만 기록한다."""
        socketserver.TCPServer.server_bind(self)
        host = str(self.server_address[0])
        self.server_name = host
        self.server_port = int(self.server_address[1])
        self.review_port = self.server_port


class _ReviewIPv6Server(_ReviewHTTPServer):
    """::1 에 묶는 서버."""

    address_family = socket.AF_INET6


class ReviewHandler(BaseHTTPRequestHandler):
    """확인 화면 요청 처리기. GET 은 화면 · 조회, POST 는 운영자 결정 저장."""

    server_version = "YTSReview/1"
    sys_version = ""

    def log_message(self, format: str, *args: Any) -> None:
        """접근 로그를 남기지 않는다."""
        return

    # --- 공통 검사 · 응답 -------------------------------------------------

    def _port(self) -> int:
        """서버가 실제로 묶인 포트."""
        return int(self.server.server_address[1])  # type: ignore[index]

    def _allowed_hosts(self) -> set[str]:
        """허용하는 Host 헤더 값."""
        port = self._port()
        return {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}

    def _allowed_origins(self) -> set[str]:
        """허용하는 Origin 헤더 값."""
        port = self._port()
        return {f"http://127.0.0.1:{port}", f"http://localhost:{port}", f"http://[::1]:{port}"}

    def _store_path(self) -> Path | None:
        """요청이 쓸 저장소 경로."""
        path: Path | None = self.server.store_path  # type: ignore[attr-defined]
        return path

    def _send_bytes(self, status: int, body: bytes, content_type: str) -> None:
        """본문과 보안 헤더를 함께 보낸다."""
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        """JSON 응답을 보낸다."""
        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8")

    def _send_error(self, status: int, message: str) -> None:
        """오류 응답(JSON 한 줄)을 보낸다."""
        self._send_json(status, {"error": message})

    def _host_ok(self) -> bool:
        """Host 헤더가 127.0.0.1 · localhost · ::1 (이 서버 포트)인지 본다(DNS 재결합 차단)."""
        return self.headers.get("Host", "") in self._allowed_hosts()

    # --- GET ---------------------------------------------------------------

    def do_GET(self) -> None:
        """화면 파일과 조회 API 를 처리한다."""
        if not self._host_ok():
            self._send_error(403, "허용하지 않는 주소")
            return
        url = urlsplit(self.path)
        if url.path == "/":
            self._send_bytes(200, INDEX_PATH.read_bytes(), "text/html; charset=utf-8")
        elif url.path == "/api/episodes":
            episodes = _read_config("episodes.json")
            listing = [
                {"key": key, "title": str(spec.get("title", key))}
                for key, spec in episodes.items()
            ]
            self._send_json(200, {"episodes": listing})
        elif url.path == "/api/queue":
            self._get_queue(parse_qs(url.query))
        else:
            self._send_error(404, "없는 주소")

    def _get_queue(self, query: dict[str, list[str]]) -> None:
        """편의 확인 줄 목록과 상태별 개수를 보낸다."""
        episodes = _read_config("episodes.json")
        key = query.get("episode", [""])[0]
        if key not in episodes:
            self._send_error(400, "알 수 없는 편")
            return
        topics = _read_config("topics.json")
        with Store(self._store_path()) as store:
            rows = review_queue(store, key, episodes, topics)
        counts = {"target": 0, "skip": 0, "unconfirmed": 0}
        for row in rows:
            counts[str(row["status"])] = counts.get(str(row["status"]), 0) + 1
        self._send_json(
            200,
            {"episode": key, "rows": rows, "counts": counts, "labels": _attr_labels()},
        )

    # --- POST --------------------------------------------------------------

    def do_POST(self) -> None:
        """운영자 결정 · 태그 거절/되살리기를 저장한다. 검사를 통과한 요청만."""
        if not self._host_ok():
            self._send_error(403, "허용하지 않는 주소")
            return
        if self.headers.get(REVIEW_HEADER) != "1":
            self._send_error(403, "요청 헤더가 없다")
            return
        origin = self.headers.get("Origin")
        if origin is not None and origin not in self._allowed_origins():
            self._send_error(403, "허용하지 않는 출처")
            return
        content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if content_type != "application/json":
            self._send_error(400, "Content-Type 은 application/json")
            return
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            self._send_error(400, "Content-Length 가 숫자가 아니다")
            return
        if length < 0:
            self._send_error(400, "Content-Length 가 음수다")
            return
        if length > MAX_BODY_BYTES:
            self._send_error(413, "본문이 너무 크다")
            return
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._send_error(400, "JSON 을 읽을 수 없다")
            return
        if not isinstance(body, dict):
            self._send_error(400, "본문은 JSON 객체여야 한다")
            return

        route = urlsplit(self.path).path
        if route == "/api/decision":
            self._post_decision(body)
        elif route == "/api/tag":
            self._post_tag(body)
        else:
            self._send_error(404, "없는 주소")

    def _post_decision(self, body: dict[str, Any]) -> None:
        """편 출연 결정(target · skip · clear)을 저장하고 그 채널의 새 줄을 보낸다."""
        episode = body.get("episode")
        channel_id = body.get("channel_id")
        status = body.get("status")
        note = body.get("note", "")
        episodes = _read_config("episodes.json")
        if (
            not isinstance(episode, str)
            or episode not in episodes
            or not _valid_channel_id(channel_id)
            or status not in DECISION_STATUSES
            or not isinstance(note, str)
            or len(note) > MAX_NOTE_CHARS
        ):
            self._send_error(400, "결정 값이 올바르지 않다")
            return
        cid = str(channel_id)
        topics = _read_config("topics.json")
        with Store(self._store_path()) as store:
            if store.channel_info(cid) is None:
                self._send_error(400, "알 수 없는 채널")
                return
            if status == "clear":
                store.clear_eligibility(cid, episode)
            else:
                store.set_eligibility(cid, episode, str(status), note, _now())
            row = _row_for(store, episode, cid, episodes, topics)
        self._send_json(200, {"row": row})

    def _post_tag(self, body: dict[str, Any]) -> None:
        """본인 표현 태그를 거절하거나 되살린다. episode 를 주면 그 편의 새 줄도 보낸다."""
        channel_id = body.get("channel_id")
        attr = body.get("attr")
        value = body.get("value")
        status = body.get("status")
        episode = body.get("episode")
        episodes = _read_config("episodes.json")
        if (
            not _valid_channel_id(channel_id)
            or not isinstance(attr, str)
            or not ATTR_RE.match(attr)
            or not isinstance(value, str)
            or not ATTR_RE.match(value)
            or status not in TAG_STATUSES
            or (episode is not None and (not isinstance(episode, str) or episode not in episodes))
        ):
            self._send_error(400, "태그 값이 올바르지 않다")
            return
        cid = str(channel_id)
        topics = _read_config("topics.json")
        with Store(self._store_path()) as store:
            if store.channel_info(cid) is None:
                self._send_error(400, "알 수 없는 채널")
                return
            try:
                store.set_tag_status(cid, attr, value, str(status), _now())
            except ValueError as exc:
                self._send_error(400, str(exc))
                return
            tags = store.self_tags(cid, include_rejected=True)
            row = (
                _row_for(store, episode, cid, episodes, topics)
                if isinstance(episode, str)
                else None
            )
        self._send_json(200, {"tags": tags, "row": row})


def _valid_channel_id(value: object) -> bool:
    """채널 ID 모양(UC + 22자)인지 본다."""
    return isinstance(value, str) and CHANNEL_ID_RE.match(value) is not None


def _row_for(
    store: Store,
    episode: str,
    channel_id: str,
    episodes: dict[str, Any],
    topics: dict[str, Any],
) -> dict[str, Any] | None:
    """편 확인 목록에서 그 채널의 줄 하나를 고른다. 목록에 없으면 None."""
    for row in review_queue(store, episode, episodes, topics):
        if row["channel_id"] == channel_id:
            found: dict[str, Any] = row
            return found
    return None


def make_server(
    store_path: Path | None,
    host: str = "127.0.0.1",
    port: int = DEFAULT_PORT,
) -> ThreadingHTTPServer:
    """확인 화면 서버를 만든다(아직 serve 하지 않는다). 포트 0 이면 빈 포트에 묶인다.

    Args:
        store_path: SQLite 경로. None 이면 기본 캐시 경로.
        host: 127.0.0.1 · localhost · ::1 중 하나.
        port: 묶을 포트.

    Returns:
        ThreadingHTTPServer (실제 포트는 server_address[1]).

    Raises:
        ValueError: host 가 허용 목록 밖일 때(밖에 열지 않는다).
    """
    if host not in ALLOWED_HOSTS:
        raise ValueError(f"로컬 주소에만 연다: {host}")
    server_cls = _ReviewIPv6Server if host == "::1" else _ReviewHTTPServer
    server = server_cls((host, port), ReviewHandler)
    server.store_path = store_path
    return server


def main(argv: list[str] | None = None) -> int:
    """확인 화면을 띄운다: python -m pipeline.review_server [--port 8770].

    Args:
        argv: 명령줄 인자. None 이면 sys.argv.

    Returns:
        종료 코드.
    """
    parser = argparse.ArgumentParser(description="출연 확인 로컬 화면")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args(argv)
    server = make_server(None, port=args.port)
    print(f"출연 확인 화면: http://127.0.0.1:{server.server_address[1]}/ (끝내려면 Ctrl+C)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
