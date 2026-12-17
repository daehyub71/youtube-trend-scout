"""Notion 주간 초안 테스트 (SPEC F18 · D49) — 가짜 HTTP 클라이언트, 네트워크 없음."""

from __future__ import annotations

import json
import pathlib
import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from typing import Any

import pytest

from pipeline import notion_draft
from pipeline.notion_draft import NotionAPI, charts, draft_markdown, markdown_blocks, publish

DB_ID = "db-test-0001"
WEEK = "2026-W51"


def _video(video_id: str, title: str, channel: str, summary: str) -> dict[str, str]:
    return {
        "video_id": video_id,
        "title": title,
        "channel_id": f"UC-{video_id}",
        "channel_title": channel,
        "summary": summary,
        "url": f"https://www.youtube.com/watch?v={video_id}",
    }


def make_report() -> dict[str, Any]:
    """숫자(조회수 · 구독자 · 순위)가 없는 리포트 자료 묶음."""
    return {
        "week": WEEK,
        "title": "채널 레이더 주간 · 12월 셋째 주",
        "published": "2026-12-17",
        "period": {"start": "2026-12-10", "end": "2026-12-16"},
        "note": "AI로 요약 · 묶음을 쓰고 원문 범위 안에서 검사한 글입니다.",
        "topics": [
            {
                "key": "hiking",
                "name": "등산",
                "buzz": {
                    "text": "겨울 설산 영상이 많았습니다.",
                    "videos": [_video("v1", "겨울 능선 종주", "산길채널", "눈 덮인 능선 1박 산행 기록")],
                },
                "clusters": [
                    {
                        "label": "겨울 설산",
                        "summary": "설산 장비와 길 찾기를 다룬 묶음",
                        "videos": [_video("v2", "아이젠 고르기", "설산이", "아이젠 선택 요령 정리")],
                    }
                ],
                "new_channels": [{"channel_id": "UC-n1", "title": "새산길", "avatar_url": "https://x/a.png"}],
                "signals": {
                    "naver": {
                        "source": "네이버 데이터랩 검색어 트렌드",
                        "keyword": "등산",
                        "points": [["2026-11-30", 42.1], ["2026-12-07", 55.0], ["2026-12-14", 61.3]],
                    },
                    "news": [
                        {
                            "title": "등산 장비 시장 성장",
                            "url": "https://news.example/1",
                            "source": "테스트일보",
                            "published": "2026-12-15",
                        }
                    ],
                },
                "growth": None,
            },
            {
                "key": "gadgets",
                "name": "스마트 기기",
                "buzz": None,
                "clusters": [],
                "new_channels": [],
                "signals": {"naver": None, "news": []},
                "growth": None,
            },
        ],
    }


class NotionStub:
    """Notion 블록 · 페이지 · 업로드 API 를 흉내 낸 가짜 HTTP 클라이언트."""

    def __init__(
        self,
        existing: list[dict[str, Any]] | None = None,
        children: list[dict[str, Any]] | None = None,
        svg_rejected: bool = False,
    ) -> None:
        self.existing = existing or []
        self.children = children or []
        self.svg_rejected = svg_rejected
        self.calls: list[tuple[str, str, Mapping[str, str], bytes | None]] = []
        self._upload_seq = 0

    def request(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None
    ) -> tuple[int, bytes]:
        self.calls.append((method, url, headers, body))
        path = url.removeprefix(notion_draft.API)
        payload: dict[str, Any] = {}
        if body and headers.get("Content-Type") == "application/json":
            payload = json.loads(body.decode("utf-8"))
        if method == "POST" and path == f"/v1/databases/{DB_ID}/query":
            return 200, _dump({"results": self.existing})
        if method == "POST" and path == "/v1/file_uploads":
            if self.svg_rejected and payload.get("content_type") == "image/svg+xml":
                return 400, _dump({"code": "validation_error"})
            self._upload_seq += 1
            return 200, _dump({"id": f"up-{self._upload_seq}", "status": "pending"})
        if method == "POST" and path.endswith("/send"):
            return 200, _dump({"status": "uploaded"})
        if method == "POST" and path == "/v1/pages":
            return 200, _dump({"id": "page-new"})
        if method == "GET" and path.startswith("/v1/blocks/"):
            return 200, _dump({"results": self.children, "has_more": False})
        return 200, _dump({})

    def urls(self, method: str) -> list[str]:
        return [url.removeprefix(notion_draft.API) for m, url, _, _ in self.calls if m == method]


def _dump(value: Mapping[str, Any]) -> bytes:
    return json.dumps(value).encode("utf-8")


def _api(stub: NotionStub) -> NotionAPI:
    return NotionAPI(stub, token="secret-token-value")


def test_draft_markdown_has_sections_and_closing() -> None:
    md = draft_markdown(make_report())
    assert md.startswith("# 채널 레이더 주간 · 12월 셋째 주")
    assert "2026-12-10 ~ 2026-12-16" in md
    assert "## 등산" in md and "## 스마트 기기" in md
    assert "### 이번 주 화제" in md
    assert "- [겨울 능선 종주](https://www.youtube.com/watch?v=v1) — 산길채널 — 눈 덮인 능선 1박 산행 기록" in md
    assert "### 소재 묶음" in md
    assert "### 새로 잡힌 채널" in md and "새산길" in md
    assert "### 유튜브 밖 신호" in md
    assert "![관심도 — 등산](chart-hiking.svg)" in md
    assert "chart-gadgets" not in md
    assert "- [등산 장비 시장 성장](https://news.example/1) — 테스트일보 · 2026-12-15" in md
    assert md.rstrip().endswith("순위 · 성장 점수는 파생 지표 수락 전이라 싣지 않았습니다.")


def test_draft_markdown_has_no_view_or_subscriber_numbers() -> None:
    md = draft_markdown(make_report())
    assert re.search(r"\d[\d,.]*\s*(회|명|만|천|구독)", md) is None


def test_charts_only_for_topics_with_naver_points() -> None:
    svgs = charts(make_report())
    assert list(svgs) == ["chart-hiking.svg"]
    root = ET.fromstring(svgs["chart-hiking.svg"])
    assert "네이버 데이터랩 검색어 트렌드" in "".join(root.itertext())


def test_markdown_blocks_maps_known_images_and_skips_unknown() -> None:
    md = "# 제목\n\n## 등산\n\n- 항목\n\n![그림](chart-hiking.svg)\n![없음](chart-x.svg)\n마지막 문단"
    blocks = markdown_blocks(md, {"chart-hiking.svg": "up-9"})
    types = [b["type"] for b in blocks]
    assert types == ["heading_2", "bulleted_list_item", "image", "paragraph"]
    image = blocks[2]["image"]
    assert image["file_upload"]["id"] == "up-9"


def test_rich_text_link_split() -> None:
    blocks = markdown_blocks("- [링크글](https://example.com/a) — 채널", {})
    rich = blocks[0]["bulleted_list_item"]["rich_text"]
    assert rich[0]["text"]["content"] == "링크글"
    assert rich[0]["text"]["link"] == {"url": "https://example.com/a"}
    assert rich[1]["text"]["content"] == " — 채널"


def test_publish_skips_published_page_without_uploads() -> None:
    stub = NotionStub(existing=[{"id": "page-1", "properties": {"상태": {"select": {"name": "공개"}}}}])
    result = publish(make_report(), _api(stub), DB_ID, converter=lambda p: b"")
    assert result == "skipped:공개"
    assert stub.urls("POST") == [f"/v1/databases/{DB_ID}/query"]


def test_publish_creates_new_page_with_draft_status() -> None:
    stub = NotionStub()
    result = publish(make_report(), _api(stub), DB_ID, converter=lambda p: b"")
    assert result == "created"
    create = next(c for c in stub.calls if c[1].endswith("/v1/pages"))
    body = json.loads(create[3].decode("utf-8"))
    assert body["parent"] == {"database_id": DB_ID}
    assert body["properties"]["상태"] == {"select": {"name": "초안"}}
    assert body["properties"]["주차"]["rich_text"][0]["text"]["content"] == WEEK
    assert body["properties"]["주제"]["multi_select"] == [{"name": "등산"}, {"name": "스마트 기기"}]
    assert body["children"][0]["type"] == "paragraph"
    assert "heading_2" in [b["type"] for b in body["children"]]
    assert "secret-token-value" not in json.dumps(body)


def test_publish_uploads_charts_in_topic_order_before_page() -> None:
    report = make_report()
    report["topics"][1]["signals"]["naver"] = {
        "source": "네이버 데이터랩 검색어 트렌드",
        "keyword": "스마트 기기",
        "points": [["2026-12-14", 20.0]],
    }
    stub = NotionStub()
    publish(report, _api(stub), DB_ID, converter=lambda p: b"")
    uploads = []
    for _, url, _, body in stub.calls:
        if url.endswith("/v1/file_uploads") and body:
            uploads.append(json.loads(body.decode("utf-8"))["filename"])
    assert uploads == ["chart-hiking.svg", "chart-gadgets.svg"]
    page_index = next(i for i, c in enumerate(stub.calls) if c[1].endswith("/v1/pages"))
    last_upload = max(i for i, c in enumerate(stub.calls) if c[1].endswith("/send"))
    assert last_upload < page_index


def test_publish_falls_back_to_png_when_notion_rejects_svg() -> None:
    stub = NotionStub(svg_rejected=True)
    seen: list[pathlib.Path] = []

    def fake_converter(svg_path: pathlib.Path) -> bytes:
        seen.append(svg_path)
        assert svg_path.read_text(encoding="utf-8").startswith("<svg")
        return b"\x89PNG-fake"

    result = publish(make_report(), _api(stub), DB_ID, converter=fake_converter)
    assert result == "created"
    assert [p.name for p in seen] == ["chart-hiking.svg"]
    png_uploads = [
        json.loads(b.decode("utf-8")) for _, u, _, b in stub.calls
        if u.endswith("/v1/file_uploads") and b and b"image/png" in b
    ]
    assert png_uploads[0]["filename"] == "chart-hiking.png"


def test_publish_updates_existing_draft_and_replaces_children() -> None:
    stub = NotionStub(
        existing=[{"id": "page-7", "properties": {"상태": {"select": {"name": "초안"}}}}],
        children=[{"id": "blk-a", "type": "paragraph"}, {"id": "blk-b", "type": "heading_2"}],
    )
    result = publish(make_report(), _api(stub), DB_ID, converter=lambda p: b"")
    assert result == "updated"
    assert "/v1/pages/page-7" in stub.urls("PATCH")
    assert "/v1/blocks/blk-a" in stub.urls("DELETE")
    assert "/v1/blocks/blk-b" in stub.urls("DELETE")
    assert "/v1/blocks/page-7/children" in stub.urls("PATCH")
    patch_page = next(c for c in stub.calls if c[1].endswith("/v1/pages/page-7"))
    assert "상태" not in json.loads(patch_page[3].decode("utf-8"))["properties"]


def test_dry_run_writes_markdown_and_svg(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch,
                                         capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("YTS_CACHE_DIR", str(tmp_path))
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / f"{WEEK}.json").write_text(json.dumps(make_report(), ensure_ascii=False), encoding="utf-8")
    code = notion_draft.main(["--week", WEEK, "--dry-run"])
    assert code == 0
    out_dir = tmp_path / "notion"
    assert (out_dir / f"{WEEK}.md").is_file()
    assert (out_dir / "chart-hiking.svg").is_file()
    assert not (out_dir / "chart-gadgets.svg").exists()
    printed = capsys.readouterr().out
    assert "chart-hiking.svg" in printed and "bytes" in printed


def test_main_rejects_bad_week(monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path) -> None:
    monkeypatch.setenv("YTS_CACHE_DIR", str(tmp_path))
    assert notion_draft.main(["--week", "../etc", "--dry-run"]) == 1


def make_issue() -> dict[str, Any]:
    """월간호 자료 묶음(숫자 없음). 주 두 개: 화제 있는 주 하나, 화제 없는 주 하나."""
    return {
        "schema": "monthly/1",
        "month": "2026-12",
        "topic": {"key": "hiking", "name": "등산"},
        "title": "등산 · 2026년 12월호(시험)",
        "test": True,
        "published": "2026-12-17",
        "period": {"start": "2026-12-01", "end": "2026-12-31"},
        "note": "AI로 요약 · 묶음을 쓰고 원문 범위 안에서 검사한 글입니다.",
        "weeks": [
            {
                "week": "2026-W50",
                "buzz": None,
                "clusters": [],
            },
            {
                "week": "2026-W51",
                "buzz": {
                    "text": "겨울 설산 영상이 많았습니다.",
                    "videos": [_video("v1", "겨울 능선 종주", "산길채널", "눈 덮인 능선 1박 산행 기록")],
                },
                "clusters": [
                    {
                        "label": "겨울 설산",
                        "summary": "설산 장비와 길 찾기를 다룬 묶음",
                        "videos": [_video("v2", "아이젠 고르기", "설산이", "아이젠 선택 요령 정리")],
                    }
                ],
            },
        ],
        "new_channels": [{"channel_id": "UC-n1", "title": "새산길", "avatar_url": "https://x/a.png"}],
        "signals": {
            "naver": {
                "source": "네이버 데이터랩 검색어 트렌드",
                "keyword": "등산",
                "points": [["2026-11-30", 42.1], ["2026-12-14", 61.3]],
            },
            "news": [
                {
                    "title": "등산 장비 시장 성장",
                    "url": "https://news.example/1",
                    "source": "테스트일보",
                    "published": "2026-12-15",
                }
            ],
        },
        "growth": None,
    }


def test_monthly_markdown_sections_and_no_numbers() -> None:
    """월간 초안: 제목 · 기간 · 주별 화제 · 소재 묶음 · 새 채널 · 유튜브 밖 신호, 숫자 없음."""
    md = notion_draft.monthly_markdown(make_issue())
    assert md.startswith("# 등산 · 2026년 12월호(시험)")
    assert "2026-12-01 ~ 2026-12-31" in md
    for head in ("## 주별 화제", "## 소재 묶음", "## 새로 잡힌 채널", "## 유튜브 밖 신호"):
        assert head in md
    assert "### 2026-W51" in md and "### 2026-W50" in md
    assert "- [겨울 능선 종주](https://www.youtube.com/watch?v=v1) — 산길채널 — 눈 덮인 능선 1박 산행 기록" in md
    assert "![관심도 — 등산](chart-2026-12-hiking.svg)" in md
    assert "- [등산 장비 시장 성장](https://news.example/1) — 테스트일보 · 2026-12-15" in md
    assert re.search(r"\d[\d,.]*\s*(회|명|만|천|구독)", md) is None
    assert md.rstrip().endswith("순위 · 성장 점수는 파생 지표 수락 전이라 싣지 않았습니다.")


def test_monthly_markdown_skips_empty_new_channel_section() -> None:
    """새로 잡힌 채널이 없으면 그 절을 싣지 않는다."""
    issue = make_issue()
    issue["new_channels"] = []
    assert "## 새로 잡힌 채널" not in notion_draft.monthly_markdown(issue)


def test_monthly_charts_named_by_month_and_topic() -> None:
    svgs = notion_draft.monthly_charts(make_issue())
    assert list(svgs) == ["chart-2026-12-hiking.svg"]
    root = ET.fromstring(svgs["chart-2026-12-hiking.svg"])
    assert "네이버 데이터랩 검색어 트렌드" in "".join(root.itertext())


def test_monthly_publish_creates_page_with_month_key() -> None:
    """페이지 칸: 주차 칸에 「달 · 주제」 키, 주제 · 기간 · 상태(초안)."""
    stub = NotionStub()
    result = notion_draft.publish_monthly(make_issue(), _api(stub), DB_ID, converter=lambda p: b"")
    assert result == "created"
    create = next(c for c in stub.calls if c[1].endswith("/v1/pages"))
    body = json.loads(create[3].decode("utf-8"))
    props = body["properties"]
    assert props["이름"]["title"][0]["text"]["content"] == "등산 · 2026년 12월호(시험)"
    assert props["주차"]["rich_text"][0]["text"]["content"] == "2026-12 · hiking"
    assert props["주제"]["multi_select"] == [{"name": "등산"}]
    assert props["기간"]["date"] == {"start": "2026-12-01", "end": "2026-12-31"}
    assert props["상태"] == {"select": {"name": "초안"}}
    assert "secret-token-value" not in json.dumps(body)


def test_monthly_publish_skips_published_and_updates_draft() -> None:
    published = NotionStub(existing=[{"id": "p1", "properties": {"상태": {"select": {"name": "공개"}}}}])
    assert notion_draft.publish_monthly(make_issue(), _api(published), DB_ID, converter=lambda p: b"") == "skipped:공개"
    assert published.urls("POST") == [f"/v1/databases/{DB_ID}/query"]
    draft = NotionStub(
        existing=[{"id": "page-9", "properties": {"상태": {"select": {"name": "초안"}}}}],
        children=[{"id": "blk-z", "type": "paragraph"}],
    )
    assert notion_draft.publish_monthly(make_issue(), _api(draft), DB_ID, converter=lambda p: b"") == "updated"
    assert "/v1/pages/page-9" in draft.urls("PATCH")
    assert "/v1/blocks/blk-z" in draft.urls("DELETE")
    patch_page = next(c for c in draft.calls if c[1].endswith("/v1/pages/page-9"))
    assert "상태" not in json.loads(patch_page[3].decode("utf-8"))["properties"]


def test_monthly_main_dry_run_writes_files(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """--month --topic --dry-run: 달 자료를 읽어 CACHE/notion 에 마크다운과 그림을 쓴다."""
    monkeypatch.setenv("YTS_CACHE_DIR", str(tmp_path))
    issue_dir = tmp_path / "reports" / "monthly" / "2026-12"
    issue_dir.mkdir(parents=True)
    (issue_dir / "hiking.json").write_text(json.dumps(make_issue(), ensure_ascii=False), encoding="utf-8")
    assert notion_draft.main(["--month", "2026-12", "--topic", "hiking", "--dry-run"]) == 0
    out_dir = tmp_path / "notion"
    assert (out_dir / "2026-12-hiking.md").is_file()
    assert (out_dir / "chart-2026-12-hiking.svg").is_file()
    assert "chart-2026-12-hiking.svg" in capsys.readouterr().out


def test_monthly_main_rejects_bad_input(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """잘못된 달 · 주제 는 오류 코드 1, 주차와 달을 같이 주거나 주제가 없으면 인자 오류."""
    monkeypatch.setenv("YTS_CACHE_DIR", str(tmp_path))
    assert notion_draft.main(["--month", "2026-12", "--topic", "../x", "--dry-run"]) == 1
    assert notion_draft.main(["--month", "2026-13", "--topic", "hiking", "--dry-run"]) == 1
    with pytest.raises(SystemExit):
        notion_draft.main(["--week", WEEK, "--month", "2026-12", "--dry-run"])
    with pytest.raises(SystemExit):
        notion_draft.main(["--month", "2026-12", "--dry-run"])
