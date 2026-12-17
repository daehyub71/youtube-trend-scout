"""Notion 주간 초안 (SPEC F18 · D49, TASKS T7-9) — 리포트 자료 JSON 을 블로그식 초안으로 바꿔 Notion DB 에 올린다.

- **API 버전 2022-06-28.** 「채널 레이더 주간」 DB 가 이 버전 기준의 속성(이름 · 주차 · 기간 ·
  상태 select · 주제 multi_select)으로 만들어졌고, 레이더 쪽 2026-03-11 클라이언트는 데이터 소스 ID ·
  마크다운 API 를 전제로 해서 이 DB 에 그대로 쓸 수 없다. 그래서 페이지 만들기 · 속성 고치기 ·
  블록 API(children 추가 · 삭제)로 본문을 쓴다. 그림은 파일 업로드(만들기 → 보내기)로 올리고
  그림 블록으로 붙인다.
- 같은 주차 페이지가 있으면 고쳐 쓰고(상태는 그대로), 상태가 「공개」인 페이지는 건드리지 않는다.
- SVG 를 Notion 이 거절하면(업로드 단계에서 오류) 맥 `qlmanage` 로 PNG 를 만들어 다시 올린다.
- 토큰은 HTTP 헤더에만 싣고 출력 · 로그 · 오류 문구에 넣지 않는다.
- 리포트 자료는 `CACHE/reports/<week>.json` 을 읽기만 한다(만드는 쪽은 pipeline/report.py).
- 월간 모드(`--month --topic`)는 `CACHE/reports/monthly/<달>/<주제>.json` 을 읽어 같은 DB 에 「달 · 주제」 키로 올린다.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Protocol

from pipeline.env import load_env
from pipeline.paths import cache_dir
from pipeline.report import parse_month
from pipeline.svgchart import line_chart_svg

API = "https://api.notion.com"
NOTION_VERSION = "2022-06-28"
PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
TITLE_PROP = "이름"
WEEK_PROP = "주차"
PERIOD_PROP = "기간"
STATUS_PROP = "상태"
TOPIC_PROP = "주제"
STATUS_DRAFT = "초안"
STATUS_PUBLISHED = "공개"
CHUNK = 100  # Notion 한 번에 붙이는 블록 수 한도
TEXT_LIMIT = 1900  # rich_text 한 조각 글자 한도(2000) 아래
WEEK_PATTERN = re.compile(r"^\d{4}-W\d{2}$")
TOPIC_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]*$")
LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
IMAGE_LINE = re.compile(r"^!\[([^\]]*)\]\(([^)\s]+)\)$")
CERT_PATH = "/etc/ssl/cert.pem"  # 맥 python.org 묶음의 빈 인증서 저장소를 피한다 (youtube.py 와 같음)
CLOSING = "순위 · 성장 점수는 파생 지표 수락 전이라 싣지 않았습니다."

Converter = Callable[[pathlib.Path], bytes]


class HttpClient(Protocol):
    """HTTP 요청 한 번 — 테스트에서는 가짜로 바꾼다."""

    def request(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> tuple[int, bytes]:
        """상태 코드와 응답 본문(바이트)을 돌려준다."""
        ...


class UrllibClient:
    """표준 라이브러리 urllib 으로 보내는 실제 클라이언트."""

    def request(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> tuple[int, bytes]:
        """요청을 보내고 (상태, 본문)을 돌려준다. 네트워크 오류는 OSError 로 올라간다."""
        req = urllib.request.Request(url, data=body, method=method, headers=dict(headers))
        if os.path.exists(CERT_PATH):
            ctx = ssl.create_default_context(cafile=CERT_PATH)
        else:
            ctx = ssl.create_default_context()
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=60) as resp:
                data: bytes = resp.read()
                return int(resp.status), data
        except urllib.error.HTTPError as err:
            return err.code, err.read()


class NotionError(Exception):
    """Notion API 오류. status 는 HTTP 상태 코드(네트워크 오류면 None)."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class NotionAPI:
    """2022-06-28 블록 API 의 필요한 호출만 감싼 클라이언트."""

    def __init__(self, client: HttpClient, token: str) -> None:
        """클라이언트와 통합 토큰을 받는다. 토큰은 헤더에만 쓴다."""
        self._client = client
        self._token = token

    def __repr__(self) -> str:
        """토큰을 드러내지 않는 표현."""
        return "NotionAPI()"

    def _call(
        self,
        method: str,
        path: str,
        body: Mapping[str, Any] | None = None,
        *,
        raw: tuple[bytes, str] | None = None,
    ) -> dict[str, Any]:
        """요청을 보내고 JSON 응답(dict)을 돌려준다. 400 이상이면 NotionError."""
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Notion-Version": NOTION_VERSION,
            "Accept": "application/json",
        }
        payload: bytes | None = None
        if raw is not None:
            payload = raw[0]
            headers["Content-Type"] = raw[1]
        elif body is not None:
            payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        try:
            status, data = self._client.request(method, API + path, headers, payload)
        except OSError as err:
            raise NotionError(f"{method} {path}: 네트워크 오류 {type(err).__name__}") from None
        parsed = _parse_json(data)
        if status >= 400:
            code = str(parsed.get("code") or "")
            raise NotionError(f"{method} {path.split('?')[0]}: HTTP {status} {code}", status)
        return parsed

    def query_by_week(self, db_id: str, week: str) -> list[dict[str, Any]]:
        """주차 속성이 같은 페이지 목록."""
        body = {"filter": {"property": WEEK_PROP, "rich_text": {"equals": week}}}
        result = self._call("POST", f"/v1/databases/{db_id}/query", body)
        return [r for r in result.get("results") or [] if isinstance(r, dict)]

    def create_page(
        self, db_id: str, properties: Mapping[str, Any], children: Sequence[Mapping[str, Any]]
    ) -> str:
        """DB 아래 새 페이지를 만들고 첫 블록 묶음(100개 이하)을 붙인다. 페이지 ID 를 돌려준다."""
        body = {
            "parent": {"database_id": db_id},
            "properties": dict(properties),
            "children": list(children),
        }
        return str(self._call("POST", "/v1/pages", body)["id"])

    def update_properties(self, page_id: str, properties: Mapping[str, Any]) -> None:
        """페이지 속성만 고친다(상태는 건드리지 않게 호출자가 뺀다)."""
        self._call("PATCH", f"/v1/pages/{page_id}", {"properties": dict(properties)})

    def list_child_ids(self, block_id: str) -> list[str]:
        """페이지 바로 아래 블록 ID 목록(페이지네이션 포함)."""
        ids: list[str] = []
        cursor: str | None = None
        while True:
            query = "?page_size=100" + (f"&start_cursor={cursor}" if cursor else "")
            result = self._call("GET", f"/v1/blocks/{block_id}/children{query}")
            for block in result.get("results") or []:
                if isinstance(block, dict) and block.get("id"):
                    ids.append(str(block["id"]))
            cursor = result.get("next_cursor")
            if not result.get("has_more") or not cursor:
                return ids
            cursor = str(cursor)

    def delete_block(self, block_id: str) -> None:
        """블록 하나를 지운다."""
        self._call("DELETE", f"/v1/blocks/{block_id}")

    def append_children(self, block_id: str, children: Sequence[Mapping[str, Any]]) -> None:
        """블록을 뒤에 붙인다. 100개씩 나눠 보낸다."""
        for start in range(0, len(children), CHUNK):
            part = list(children[start : start + CHUNK])
            self._call("PATCH", f"/v1/blocks/{block_id}/children", {"children": part})

    def upload_file(self, filename: str, data: bytes, content_type: str) -> str:
        """파일 업로드(만들기 → 보내기). 성공하면 업로드 ID. 업로드 상태가 uploaded 가 아니면 오류."""
        created = self._call(
            "POST", "/v1/file_uploads", {"filename": filename, "content_type": content_type}
        )
        upload_id = str(created.get("id") or "")
        if not upload_id:
            raise NotionError(f"파일 업로드 응답에 id 가 없다: {filename}")
        boundary = "ytsboundary" + upload_id.replace("-", "")
        name = filename.replace('"', "")
        head = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
            f"Content-Type: {content_type}\r\n\r\n"
        )
        body = head.encode("utf-8") + data + f"\r\n--{boundary}--\r\n".encode()
        sent = self._call(
            "POST",
            f"/v1/file_uploads/{upload_id}/send",
            raw=(body, f"multipart/form-data; boundary={boundary}"),
        )
        if sent.get("status") != "uploaded":
            raise NotionError(f"파일 올리기 상태가 {sent.get('status')}: {filename}")
        return upload_id


def _parse_json(data: bytes) -> dict[str, Any]:
    """JSON 객체가 아니면 빈 dict."""
    try:
        value = json.loads(data.decode("utf-8")) if data else {}
    except (ValueError, UnicodeDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _text_chunks(text: str) -> list[dict[str, Any]]:
    """글을 한 조각 글자 한도 안으로 나눠 rich_text 조각 목록을 만든다."""
    return [
        {"type": "text", "text": {"content": text[i : i + TEXT_LIMIT]}}
        for i in range(0, len(text), TEXT_LIMIT)
    ] or [{"type": "text", "text": {"content": ""}}]


def rich_text(text: str) -> list[dict[str, Any]]:
    """`[글](주소)` 는 링크로, 나머지는 평문으로 rich_text 를 만든다."""
    pieces: list[dict[str, Any]] = []
    pos = 0
    for match in LINK.finditer(text):
        pieces += _text_chunks(text[pos : match.start()]) if match.start() > pos else []
        for chunk in _text_chunks(match.group(1)):
            chunk["text"]["link"] = {"url": match.group(2)}
            pieces.append(chunk)
        pos = match.end()
    if pos < len(text):
        pieces += _text_chunks(text[pos:])
    return pieces or [{"type": "text", "text": {"content": ""}}]


def markdown_blocks(markdown: str, uploads: Mapping[str, str]) -> list[dict[str, Any]]:
    """초안 마크다운을 Notion 블록 목록으로 바꾼다.

    지원하는 줄: `# ` (제목 줄은 페이지 이름으로 가므로 건너뜀), `## `, `### `, `- `,
    `![설명](파일명)` (uploads 에 있는 그림만 그림 블록), 그 밖은 문단, 빈 줄은 무시.

    Args:
        markdown: draft_markdown 이 만든 글.
        uploads: 그림 파일명 → Notion 업로드 ID.

    Returns:
        블록 dict 목록.
    """
    blocks: list[dict[str, Any]] = []
    for raw in markdown.split("\n"):
        line = raw.strip()
        if not line or line.startswith("# "):
            continue
        image = IMAGE_LINE.match(line)
        if image:
            upload_id = uploads.get(image.group(2))
            if upload_id is None:
                continue
            blocks.append(
                {
                    "object": "block",
                    "type": "image",
                    "image": {
                        "type": "file_upload",
                        "file_upload": {"id": upload_id},
                        "caption": rich_text(image.group(1)) if image.group(1) else [],
                    },
                }
            )
            continue
        if line.startswith("### "):
            kind, body = "heading_3", line[4:]
        elif line.startswith("## "):
            kind, body = "heading_2", line[3:]
        elif line.startswith("- "):
            kind, body = "bulleted_list_item", line[2:]
        else:
            kind, body = "paragraph", line
        blocks.append(
            {"object": "block", "type": kind, kind: {"rich_text": rich_text(body)}}
        )
    return blocks


def load_report(week: str) -> dict[str, Any]:
    """CACHE/reports/<week>.json 을 읽는다.

    Raises:
        ValueError: 주차 형식이 아닐 때(경로를 막으려는 입력 차단).
        FileNotFoundError: 리포트 자료가 없을 때.
    """
    if not WEEK_PATTERN.match(week):
        raise ValueError(f"주차 형식이 아니다(예: 2026-W51): {week}")
    path = cache_dir() / "reports" / f"{week}.json"
    if not path.is_file():
        raise FileNotFoundError(f"리포트 자료가 없다: {path}")
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def _topic_lines(topic: Mapping[str, Any]) -> list[str]:
    """주제 한 덩어리의 마크다운 줄."""
    key = str(topic["key"])
    name = str(topic["name"])
    signals = topic.get("signals") or {}
    lines = [f"## {name}", ""]
    buzz = topic.get("buzz")
    if buzz:
        lines += ["### 이번 주 화제", "", str(buzz["text"]), ""]
        for video in buzz.get("videos") or []:
            lines.append(_video_bullet(video))
        lines.append("")
    clusters = topic.get("clusters") or []
    if clusters:
        lines += ["### 소재 묶음", ""]
        for cluster in clusters:
            lines.append(f"- {cluster['label']} — {cluster['summary']}")
            for video in cluster.get("videos") or []:
                lines.append(_video_bullet(video))
        lines.append("")
    new_channels = topic.get("new_channels") or []
    if new_channels:
        names = " · ".join(str(c["title"]) for c in new_channels)
        lines += ["### 새로 잡힌 채널", "", names, ""]
    naver = signals.get("naver")
    news = signals.get("news") or []
    lines += ["### 유튜브 밖 신호", ""]
    if naver and naver.get("points"):
        lines += [f"![관심도 — {name}](chart-{key}.svg)", ""]
    for item in news:
        lines.append(f"- [{item['title']}]({item['url']}) — {item['source']} · {item['published']}")
    if not naver and not news:
        lines.append("이번 주 잡힌 신호가 없습니다.")
    lines.append("")
    return lines


def _video_bullet(video: Mapping[str, Any]) -> str:
    """영상 한 줄: 제목(링크) — 채널 — 요약."""
    return f"- [{video['title']}]({video['url']}) — {video['channel_title']} — {video['summary']}"


def draft_markdown(report: Mapping[str, Any]) -> str:
    """리포트 자료 → 블로그식 한국어 초안 마크다운.

    숫자(조회수 · 구독자 · 순위 · 평균)는 자료에 없어 넣지 않는다. 관심도 그림은
    `chart-<주제 키>.svg` 파일명으로 가리키며, 그림 파일은 charts() 가 만든다.
    """
    period = report["period"]
    lines = [
        f"# {report['title']}",
        "",
        f"{period['start']} ~ {period['end']} 한 주의 채널 레이더 자료입니다.",
        "",
        str(report["note"]),
        "",
    ]
    for topic in report.get("topics") or []:
        lines += _topic_lines(topic)
    lines += [CLOSING, ""]
    return "\n".join(lines)


def charts(report: Mapping[str, Any]) -> dict[str, str]:
    """파일명 → SVG 문서. 네이버 관심도 값이 있는 주제만 그린다(순서는 주제 순서)."""
    out: dict[str, str] = {}
    for topic in report.get("topics") or []:
        naver = (topic.get("signals") or {}).get("naver")
        if not naver or not naver.get("points"):
            continue
        points = [(str(d), float(v)) for d, v in naver["points"]]
        svg = line_chart_svg(points, f"{topic['name']} 관심도", str(naver["source"]))
        out[f"chart-{topic['key']}.svg"] = svg
    return out


def qlmanage_png(svg_path: pathlib.Path) -> bytes:
    """맥 `qlmanage` 로 SVG 를 PNG 로 바꾼 바이트. 결과는 같은 폴더에 `<이름>.svg.png` 로 나온다.

    Raises:
        RuntimeError: 변환 결과 파일이 없을 때.
    """
    subprocess.run(
        ["qlmanage", "-t", "-s", "1600", "-o", str(svg_path.parent), str(svg_path)],
        check=True,
        capture_output=True,
        timeout=120,
    )
    produced = sorted(svg_path.parent.glob(f"{svg_path.name}*.png"))
    if not produced:
        raise RuntimeError(f"qlmanage 가 PNG 를 만들지 못했다: {svg_path.name}")
    return produced[0].read_bytes()


def _upload_chart(
    api: NotionAPI, name: str, svg: str, converter: Converter, workdir: pathlib.Path
) -> str:
    """SVG 를 먼저 올리고, Notion 이 거절하면 PNG 로 바꿔 올린다. 업로드 ID 를 돌려준다."""
    try:
        return api.upload_file(name, svg.encode("utf-8"), "image/svg+xml")
    except NotionError:
        svg_path = workdir / name
        svg_path.write_text(svg, encoding="utf-8")
        png = converter(svg_path)
        return api.upload_file(name[: -len(".svg")] + ".png", png, "image/png")


def _properties(report: Mapping[str, Any]) -> dict[str, Any]:
    """페이지 속성(상태 제외)."""
    period = report["period"]
    return {
        TITLE_PROP: {"title": [{"type": "text", "text": {"content": str(report["title"])[:2000]}}]},
        WEEK_PROP: {"rich_text": [{"type": "text", "text": {"content": str(report["week"])}}]},
        PERIOD_PROP: {"date": {"start": period["start"], "end": period["end"]}},
        TOPIC_PROP: {
            "multi_select": [{"name": str(t["name"])} for t in report.get("topics") or []]
        },
    }


def _status_name(page: Mapping[str, Any]) -> str | None:
    """페이지의 상태 select 이름."""
    prop = (page.get("properties") or {}).get(STATUS_PROP) or {}
    select = prop.get("select") if isinstance(prop, dict) else None
    name = select.get("name") if isinstance(select, dict) else None
    return str(name) if isinstance(name, str) else None


def _sync_page(
    key: str,
    properties: dict[str, Any],
    markdown: str,
    svgs: Mapping[str, str],
    api: NotionAPI,
    db_id: str,
    converter: Converter,
) -> str:
    """키(주차 칸 값)가 같은 페이지를 만들거나 고친다. 결과: created · updated · skipped:공개.

    그림을 먼저 올린다(업로드 ID 는 1시간 안에 붙여야 한다). 공개 페이지는 그림도 올리지 않는다.
    """
    existing = api.query_by_week(db_id, key)
    if existing and _status_name(existing[0]) == STATUS_PUBLISHED:
        return "skipped:공개"
    with tempfile.TemporaryDirectory() as tmp:
        workdir = pathlib.Path(tmp)
        uploads: dict[str, str] = {}
        for name, svg in svgs.items():
            uploads[name] = _upload_chart(api, name, svg, converter, workdir)
    blocks = markdown_blocks(markdown, uploads)
    if existing:
        page_id = str(existing[0]["id"])
        api.update_properties(page_id, properties)
        for block_id in api.list_child_ids(page_id):
            api.delete_block(block_id)
        api.append_children(page_id, blocks)
        return "updated"
    properties[STATUS_PROP] = {"select": {"name": STATUS_DRAFT}}
    page_id = api.create_page(db_id, properties, blocks[:CHUNK])
    api.append_children(page_id, blocks[CHUNK:])
    return "created"


def publish(
    report: Mapping[str, Any],
    api: NotionAPI,
    db_id: str,
    *,
    converter: Converter = qlmanage_png,
) -> str:
    """주차 페이지를 만들거나 고친다. 결과: created · updated · skipped:공개.

    그림을 먼저 올린다(업로드 ID 는 1시간 안에 붙여야 한다). 공개 페이지는 그림도 올리지 않는다.
    """
    return _sync_page(
        str(report["week"]), _properties(report), draft_markdown(report), charts(report), api, db_id, converter
    )


def monthly_key(issue: Mapping[str, Any]) -> str:
    """월간 페이지의 주차 칸 값: 「2027-01 · hiking」."""
    return f"{issue['month']} · {issue['topic']['key']}"


def _monthly_chart_name(issue: Mapping[str, Any]) -> str:
    """월간 관심도 그림 파일명: chart-<달>-<주제>.svg."""
    return f"chart-{issue['month']}-{issue['topic']['key']}.svg"


def load_monthly(month: str, topic: str) -> dict[str, Any]:
    """CACHE/reports/monthly/<달>/<주제>.json 을 읽는다.

    Raises:
        ValueError: 달 · 주제 형식이 틀렸을 때(경로를 막으려는 입력 차단).
        FileNotFoundError: 월간호 자료가 없을 때.
    """
    parse_month(month)
    if not TOPIC_PATTERN.match(topic):
        raise ValueError(f"주제 키 형식이 아니다: {topic}")
    path = cache_dir() / "reports" / "monthly" / month / f"{topic}.json"
    if not path.is_file():
        raise FileNotFoundError(f"월간호 자료가 없다: {path}")
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def monthly_markdown(issue: Mapping[str, Any]) -> str:
    """월간호 자료 → 블로그식 한국어 초안 마크다운(숫자 없음)."""
    topic = issue["topic"]
    period = issue["period"]
    lines = [
        f"# {issue['title']}",
        "",
        f"{period['start']} ~ {period['end']} 한 달의 {topic['name']} 자료입니다.",
        "",
        str(issue["note"]),
        "",
        "## 주별 화제",
        "",
    ]
    weeks = issue.get("weeks") or []
    for week in weeks:
        lines += [f"### {week['week']}", ""]
        buzz = week.get("buzz")
        if buzz:
            lines += [str(buzz["text"]), ""]
            lines += [_video_bullet(video) for video in buzz.get("videos") or []]
            lines.append("")
        else:
            lines += ["이 주는 화제 자료가 없습니다.", ""]
    if not weeks:
        lines += ["이번 달 화제 자료가 없습니다.", ""]
    clusters = [c for week in weeks for c in week.get("clusters") or []]
    if clusters:
        lines += ["## 소재 묶음", ""]
        for cluster in clusters:
            lines.append(f"- {cluster['label']} — {cluster['summary']}")
            lines += [_video_bullet(video) for video in cluster.get("videos") or []]
        lines.append("")
    new_channels = issue.get("new_channels") or []
    if new_channels:
        names = " · ".join(str(c["title"]) for c in new_channels)
        lines += ["## 새로 잡힌 채널", "", names, ""]
    naver = (issue.get("signals") or {}).get("naver")
    news = (issue.get("signals") or {}).get("news") or []
    lines += ["## 유튜브 밖 신호", ""]
    if naver and naver.get("points"):
        lines += [f"![관심도 — {topic['name']}]({_monthly_chart_name(issue)})", ""]
    for item in news:
        lines.append(f"- [{item['title']}]({item['url']}) — {item['source']} · {item['published']}")
    if not naver and not news:
        lines.append("이번 달 잡힌 신호가 없습니다.")
    lines += ["", CLOSING, ""]
    return "\n".join(lines)


def monthly_charts(issue: Mapping[str, Any]) -> dict[str, str]:
    """관심도 그림 파일명 → SVG 문서. 네이버 값이 없으면 빈 사전."""
    naver = (issue.get("signals") or {}).get("naver")
    if not naver or not naver.get("points"):
        return {}
    points = [(str(d), float(v)) for d, v in naver["points"]]
    title = f"{issue['topic']['name']} 관심도"
    return {_monthly_chart_name(issue): line_chart_svg(points, title, str(naver["source"]))}


def _monthly_properties(issue: Mapping[str, Any]) -> dict[str, Any]:
    """월간 페이지 속성(상태 제외): 제목 · 주차 칸(달 · 주제 키) · 기간 · 주제 하나."""
    period = issue["period"]
    return {
        TITLE_PROP: {"title": [{"type": "text", "text": {"content": str(issue["title"])[:2000]}}]},
        WEEK_PROP: {"rich_text": [{"type": "text", "text": {"content": monthly_key(issue)}}]},
        PERIOD_PROP: {"date": {"start": period["start"], "end": period["end"]}},
        TOPIC_PROP: {"multi_select": [{"name": str(issue["topic"]["name"])}]},
    }


def publish_monthly(
    issue: Mapping[str, Any],
    api: NotionAPI,
    db_id: str,
    *,
    converter: Converter = qlmanage_png,
) -> str:
    """월간호 페이지를 만들거나 고친다(키: 「달 · 주제」). 결과: created · updated · skipped:공개."""
    return _sync_page(
        monthly_key(issue),
        _monthly_properties(issue),
        monthly_markdown(issue),
        monthly_charts(issue),
        api,
        db_id,
        converter,
    )


def dry_run_monthly(issue: Mapping[str, Any]) -> dict[str, int]:
    """CACHE/notion/ 에 월간 초안 마크다운과 그림 SVG 를 쓴다(네트워크 없음). 파일 이름 → 바이트 수."""
    out_dir = cache_dir() / "notion"
    out_dir.mkdir(parents=True, exist_ok=True)
    md_path = out_dir / f"{issue['month']}-{issue['topic']['key']}.md"
    md_path.write_text(monthly_markdown(issue), encoding="utf-8")
    sizes = {md_path.name: md_path.stat().st_size}
    for name, svg in monthly_charts(issue).items():
        path = out_dir / name
        path.write_text(svg, encoding="utf-8")
        sizes[name] = path.stat().st_size
    return sizes


def dry_run(report: Mapping[str, Any]) -> dict[str, int]:
    """CACHE/notion/ 에 초안 마크다운과 그림 SVG 를 쓴다(네트워크 없음). 파일 이름 → 바이트 수."""
    out_dir = cache_dir() / "notion"
    out_dir.mkdir(parents=True, exist_ok=True)
    week = str(report["week"])
    md_path = out_dir / f"{week}.md"
    md_path.write_text(draft_markdown(report), encoding="utf-8")
    sizes = {md_path.name: md_path.stat().st_size}
    for name, svg in charts(report).items():
        path = out_dir / name
        path.write_text(svg, encoding="utf-8")
        sizes[name] = path.stat().st_size
    return sizes


def main(argv: Sequence[str] | None = None) -> int:
    """CLI: `--week 2026-W51 [--dry-run]` 또는 `--month 2026-12 --topic hiking [--dry-run]`."""
    parser = argparse.ArgumentParser(description="주간 리포트 · 월간호를 Notion 초안으로 올린다")
    parser.add_argument("--week", default=None, help="ISO 주 (예: 2026-W51)")
    parser.add_argument("--month", default=None, help="월간호 달 (예: 2026-12)")
    parser.add_argument("--topic", default=None, help="월간호 주제 키 (--month 와 함께)")
    parser.add_argument("--dry-run", action="store_true", help="네트워크 없이 CACHE/notion/ 에 쓴다")
    args = parser.parse_args(argv)
    if args.week and args.month:
        parser.error("--week 와 --month 는 같이 쓸 수 없다")
    if args.month and not args.topic:
        parser.error("--month 에는 --topic 이 필요하다")
    if not args.week and not args.month:
        parser.error("--week 또는 --month 가 필요하다")
    monthly = bool(args.month)
    try:
        if monthly:
            data = load_monthly(str(args.month), str(args.topic))
        else:
            data = load_report(str(args.week))
    except (ValueError, FileNotFoundError) as err:
        print(f"오류: {err}", file=sys.stderr)
        return 1
    if args.dry_run:
        sizes = dry_run_monthly(data) if monthly else dry_run(data)
        for name, size in sizes.items():
            print(f"{name}\t{size} bytes")
        return 0
    env = load_env(PROJECT_ROOT / ".env")
    token = env.get("NOTION_TOKEN", "")
    db_id = env.get("NOTION_DATABASE_ID", "")
    if not token or not db_id:
        print("오류: .env 에 NOTION_TOKEN · NOTION_DATABASE_ID 가 필요하다", file=sys.stderr)
        return 1
    api = NotionAPI(UrllibClient(), token)
    try:
        result = publish_monthly(data, api, db_id) if monthly else publish(data, api, db_id)
    except NotionError as err:
        print(f"오류: {err}", file=sys.stderr)
        return 1
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
