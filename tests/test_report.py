"""pipeline.report 테스트 — 주 계산 · 제목 · 영상 · 신규 채널 · 네이버 · 뉴스 · 색인 · 숫자 없음.

임시 저장소와 임시 자료 폴더만 쓴다. 네트워크는 호출하지 않는다.
"""

from __future__ import annotations

import datetime as dt
import json
import pathlib
from typing import Any

import pytest

from pipeline import report
from pipeline.publish_check import check_reports
from pipeline.report import (
    build_monthly,
    build_report,
    default_week,
    month_title,
    new_channels,
    parse_month,
    parse_week,
    update_index,
    week_title,
    weeks_in_month,
    write_monthly,
    write_report,
)
from pipeline.store import Store


@pytest.fixture(autouse=True)
def _no_site_filter(monkeypatch: pytest.MonkeyPatch) -> None:
    """가짜 저장소엔 순위표 자료가 없으므로 사이트 주제 채널 거르기를 끈다(따로 시험)."""
    monkeypatch.setattr(report, "site_topic_ids", lambda store, topic: None)

CH_A = "UCfakeAAAAAAAAAAAAAAAAAA"
CH_B = "UCfakeBBBBBBBBBBBBBBBBBB"
WEEK = "2026-W51"
TODAY = dt.date(2026, 12, 17)


def _write(path: pathlib.Path, data: Any) -> None:
    """JSON 을 만들고 쓴다(폴더도 만든다)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _cache(tmp_path: pathlib.Path) -> pathlib.Path:
    """가짜 자료 폴더: 요약 · 화제 · 뉴스 · 네이버 원본."""
    cache = tmp_path / "cache"
    _write(cache / "summaries" / "hiking.json", {
        "schema": "summaries/1", "topic": "hiking", "asof": "2026-12-17T09:00:00Z",
        "videos": {
            "v1": {"channel_id": CH_A, "title": "눈 덮인 능선 3시간 산행", "published_at": "",
                   "summary": "겨울 산행 기록", "picked": ["week"]},
            "v2": {"channel_id": CH_B, "title": "겨울 등산 장비 고르기", "published_at": "",
                   "summary": "장비 소개", "picked": ["week"]},
        },
        "rejected": {},
    })
    _write(cache / "buzz" / f"hiking-{WEEK}.json", {
        "schema": "buzz/1", "topic": "hiking", "week": WEEK, "asof": "x",
        "buzz": {"text": "이번 주에는 겨울 산행이 많았습니다.", "video_ids": ["v1", "v2"]},
        "clusters": [{"label": "겨울 산행", "summary": "능선 기록입니다.", "video_ids": ["v1", "v2"]}],
        "issues": [],
    })
    _write(cache / "news" / f"hiking-{WEEK}.json", {
        "schema": "news/1", "topic": "hiking", "week": WEEK, "asof": "2026-12-17",
        "items": [{"title": "겨울 등산 기사", "url": "https://news.example.test/a/1",
                   "source": "가짜 신문", "published": "2026-12-16"}],
        "failed_feeds": [],
    })
    points = [{"period": f"2026-10-{d:02d}", "ratio": float(d)} for d in range(1, 29, 7)]
    points += [{"period": f"2026-11-{d:02d}", "ratio": 20.0 + d} for d in range(1, 29, 7)]
    points += [{"period": f"2026-12-{d:02d}", "ratio": 30.0 + d} for d in range(1, 15, 7)]
    _write(cache / "radar" / "2026-12-16" / "naver_1.json", {
        "results": [{"title": "hiking", "keywords": ["등산"], "data": points}],
    })
    return cache


def _store(folder: pathlib.Path) -> Store:
    """임시 저장소(folder/db.sqlite): CH_A 는 이번 주 처음 잡힌 등산 채널, CH_B 는 한 달 전 채널."""
    store = Store(folder / "db.sqlite")
    store.upsert_channel(CH_A, "가짜산악회", "", "소개", "test", "2026-12-14T03:00:00Z", "https://img.test/a.jpg")
    store.link_topic(CH_A, "hiking", "등산", "2026-12-14T03:00:00Z")
    store.upsert_channel(CH_B, "다른채널", "", "소개", "test", "2026-11-01T03:00:00Z")
    store.link_topic(CH_B, "hiking", "등산", "2026-11-01T03:00:00Z")
    return store


def test_report_parse_week_and_default() -> None:
    """ISO 주는 월~일, 기본 주는 어제가 속한 주."""
    assert parse_week("2026-W51") == (dt.date(2026, 12, 14), dt.date(2026, 12, 20))
    assert default_week(TODAY) == "2026-W51"
    assert default_week(dt.date(2026, 12, 14)) == "2026-W50"


def test_report_week_title_uses_thursday() -> None:
    """제목은 주의 목요일이 속한 달과 주차를 쓴다."""
    assert week_title(dt.date(2026, 12, 14)) == "채널 레이더 주간 · 12월 셋째 주"


def test_report_build_matches_contract_shape(tmp_path: pathlib.Path) -> None:
    """계약 §2 모양: 주제별 buzz · clusters · new_channels · signals · growth null."""
    cache = _cache(tmp_path)
    store = _store(tmp_path)
    data = build_report(WEEK, ["hiking", "gadgets"], store, cache, today=TODAY)
    store.close()
    assert data["week"] == WEEK
    assert data["period"] == {"start": "2026-12-14", "end": "2026-12-20"}
    assert data["published"] == "2026-12-17"
    assert [t["key"] for t in data["topics"]] == ["hiking", "gadgets"]
    hiking = data["topics"][0]
    assert hiking["name"] == "등산"
    assert hiking["buzz"]["videos"][0] == {
        "video_id": "v1",
        "title": "눈 덮인 능선 3시간 산행",
        "channel_id": CH_A,
        "channel_title": "가짜산악회",
        "summary": "겨울 산행 기록",
        "url": "https://www.youtube.com/watch?v=v1",
    }
    assert hiking["clusters"][0]["label"] == "겨울 산행"
    assert hiking["growth"] is None


def test_report_new_channels_only_first_seen_in_period(tmp_path: pathlib.Path) -> None:
    """이번 주 처음 잡히고 주제에 연결된 채널만 싣는다(CH_B 는 빠진다)."""
    cache = _cache(tmp_path)
    store = _store(tmp_path)
    data = build_report(WEEK, ["hiking"], store, cache, today=TODAY)
    store.close()
    new = data["topics"][0]["new_channels"]
    assert [c["channel_id"] for c in new] == [CH_A]
    assert new[0]["avatar_url"] == "https://img.test/a.jpg"


def test_report_naver_signal_last_twelve_points(tmp_path: pathlib.Path) -> None:
    """네이버 흐름: 주제의 첫 검색어, 최근 12점 이하, 출처 표기."""
    cache = _cache(tmp_path)
    store = _store(tmp_path)
    data = build_report(WEEK, ["hiking", "gadgets"], store, cache, today=TODAY)
    store.close()
    naver = data["topics"][0]["signals"]["naver"]
    assert naver["keyword"] == "등산"
    assert naver["source"] == "네이버 데이터랩 검색어 트렌드"
    assert len(naver["points"]) <= 12
    assert naver["points"][-1][0] == "2026-12-08"
    assert data["topics"][1]["signals"]["naver"] is None


def test_report_news_signal_from_file(tmp_path: pathlib.Path) -> None:
    """뉴스는 뉴스 파일의 기사를 그대로 싣는다(최대 6건)."""
    cache = _cache(tmp_path)
    store = _store(tmp_path)
    data = build_report(WEEK, ["hiking", "gadgets"], store, cache, today=TODAY)
    store.close()
    news = data["topics"][0]["signals"]["news"]
    assert news == [{"title": "겨울 등산 기사", "url": "https://news.example.test/a/1",
                     "source": "가짜 신문", "published": "2026-12-16"}]
    assert data["topics"][1]["signals"]["news"] == []
    assert data["topics"][1]["buzz"] is None


def test_report_has_no_numbers_except_naver_points(tmp_path: pathlib.Path) -> None:
    """숫자는 네이버 흐름 점에만 있다. 다른 곳에 숫자가 있으면 검사가 잡는다."""
    cache = _cache(tmp_path)
    store = _store(tmp_path)
    data = build_report(WEEK, ["hiking"], store, cache, today=TODAY)
    store.close()
    assert check_reports({f"reports/{WEEK}.json": data}) == []
    data["topics"][0]["new_channels"][0]["subscribers"] = 8560
    problems = check_reports({f"reports/{WEEK}.json": data})
    assert any("숫자" in p for p in problems)


def test_report_index_newest_first_and_replaces_same_week(tmp_path: pathlib.Path) -> None:
    """index.json 은 최신 주가 앞에 오고, 같은 주는 한 줄로 바뀐다."""
    out = tmp_path / "reports"
    out.mkdir()
    def rep(week: str) -> dict[str, Any]:
        return {"week": week, "title": "t", "published": "2026-12-10", "topics": [{"key": "hiking"}]}

    update_index(rep("2026-W49"), out)
    update_index(rep("2026-W51"), out)
    index = update_index(rep("2026-W49"), out)
    assert [row["week"] for row in index["reports"]] == ["2026-W51", "2026-W49"]


def test_report_write_creates_week_file_and_index(tmp_path: pathlib.Path) -> None:
    """write_report 는 <주>.json 과 index.json 을 쓴다."""
    cache = _cache(tmp_path)
    store = _store(tmp_path)
    data = build_report(WEEK, ["hiking"], store, cache, today=TODAY)
    store.close()
    path = write_report(data, cache)
    assert path == cache / "reports" / f"{WEEK}.json"
    index = json.loads((cache / "reports" / "index.json").read_text(encoding="utf-8"))
    assert index["reports"][0]["week"] == WEEK
    assert index["reports"][0]["topics"] == ["hiking"]


def test_report_empty_cache_gives_nulls_and_empties(tmp_path: pathlib.Path) -> None:
    """자료가 하나도 없어도 빈 칸(null · 빈 목록)으로 리포트를 만든다."""
    store = Store(tmp_path / "db.sqlite")
    data = build_report(WEEK, ["ai-tools"], store, tmp_path / "empty", today=TODAY)
    store.close()
    topic = data["topics"][0]
    assert topic["buzz"] is None
    assert topic["clusters"] == []
    assert topic["new_channels"] == []
    assert topic["signals"] == {"naver": None, "news": []}
    assert report.ORDINALS[0] == "첫째"


def test_report_new_channels_respects_allowed_set(tmp_path: pathlib.Path) -> None:
    """사이트 주제 화면에 없는 채널(확인 전 · 주제 아님)은 새로 잡힌 채널에도 싣지 않는다."""
    store = _store(tmp_path)
    start, end = parse_week(WEEK)
    period = (start, end)
    everyone = new_channels(store, "hiking", *period)
    assert everyone
    kept = new_channels(store, "hiking", *period, allowed=set())
    assert kept == []
    only_first = new_channels(store, "hiking", *period, allowed={everyone[0]["channel_id"]})
    assert [c["channel_id"] for c in only_first] == [everyone[0]["channel_id"]]


def test_report_new_channels_empty_when_tracking_started_this_week(tmp_path: pathlib.Path) -> None:
    """주제 추적을 이번 주에 시작했으면(모든 채널이 이번 주에 처음 잡힘) 「새로 잡힌 채널」은 비운다."""
    store = Store(tmp_path / "first.sqlite")
    store.upsert_channel(CH_A, "가짜산악회", "", "소개", "test", "2026-12-15T03:00:00Z")
    store.link_topic(CH_A, "hiking", "등산", "2026-12-15T03:00:00Z")
    store.upsert_channel(CH_B, "다른채널", "", "소개", "test", "2026-12-16T03:00:00Z")
    store.link_topic(CH_B, "hiking", "등산", "2026-12-16T03:00:00Z")
    assert new_channels(store, "hiking", *parse_week(WEEK)) == []
    store.close()


def _issue(month: str, topic: str, title: str, name: str = "등산") -> dict[str, Any]:
    """write_monthly 가 쓰는 칸만 가진 가짜 월간호."""
    return {
        "schema": "monthly/1",
        "month": month,
        "topic": {"key": topic, "name": name},
        "title": title,
        "test": True,
        "published": "2026-12-17",
    }


def test_monthly_parse_month_and_rejects_bad_form() -> None:
    """달 문자열은 YYYY-MM 만 받고, 달의 첫날 · 끝날을 돌려준다."""
    assert parse_month("2027-01") == (dt.date(2027, 1, 1), dt.date(2027, 1, 31))
    assert parse_month("2026-12") == (dt.date(2026, 12, 1), dt.date(2026, 12, 31))
    for bad in ("2027-1", "2027-13", "2027-00", "2027/01", "27-01"):
        with pytest.raises(ValueError):
            parse_month(bad)


def test_monthly_weeks_assigned_by_thursday() -> None:
    """ISO 주의 목요일이 속한 달에 주를 넣는다(오래된 주가 앞)."""
    assert weeks_in_month("2026-12") == ["2026-W49", "2026-W50", "2026-W51", "2026-W52", "2026-W53"]
    assert weeks_in_month("2027-01") == ["2027-W01", "2027-W02", "2027-W03", "2027-W04"]


def test_monthly_title_and_test_flag() -> None:
    """제목은 「주제 · 연도년 월호」, 시험호는 뒤에 (시험)."""
    assert month_title("2027-01", "등산") == "등산 · 2027년 1월호"
    assert month_title("2026-12", "등산", test=True) == "등산 · 2026년 12월호(시험)"


def test_monthly_build_uses_month_weeks_with_buzz(tmp_path: pathlib.Path) -> None:
    """계약 MonthlyIssue 모양: 달 안 주 중 화제 파일이 있는 주만, 채널 · 뉴스 · 네이버, growth 없음."""
    cache = _cache(tmp_path)
    store = _store(cache)
    issue = build_monthly("2026-12", "hiking", store, cache, today=TODAY, test=True)
    store.close()
    assert issue["schema"] == "monthly/1"
    assert issue["month"] == "2026-12"
    assert issue["topic"] == {"key": "hiking", "name": "등산"}
    assert issue["title"] == "등산 · 2026년 12월호(시험)"
    assert issue["test"] is True
    assert issue["published"] == "2026-12-17"
    assert issue["period"] == {"start": "2026-12-01", "end": "2026-12-31"}
    assert [w["week"] for w in issue["weeks"]] == [WEEK]
    week = issue["weeks"][0]
    assert week["buzz"]["videos"][0]["video_id"] == "v1"
    assert week["clusters"][0]["label"] == "겨울 산행"
    assert [c["channel_id"] for c in issue["new_channels"]] == [CH_A]
    assert issue["signals"]["naver"]["keyword"] == "등산"
    assert [n["url"] for n in issue["signals"]["news"]] == ["https://news.example.test/a/1"]
    assert issue["growth"] is None


def test_monthly_news_merged_deduped_newest_first(tmp_path: pathlib.Path) -> None:
    """달 안 여러 주의 뉴스를 합치고 url 중복을 뺀 뒤 최신 순으로 놓는다."""
    cache = _cache(tmp_path)
    store = _store(cache)
    _write(cache / "news" / "hiking-2026-W49.json", {
        "items": [
            {"title": "오래된 기사", "url": "https://news.example.test/old", "source": "가짜 신문",
             "published": "2026-12-02"},
            {"title": "겨울 등산 기사", "url": "https://news.example.test/a/1", "source": "가짜 신문",
             "published": "2026-12-16"},
        ],
    })
    issue = build_monthly("2026-12", "hiking", store, cache, today=TODAY)
    store.close()
    urls = [n["url"] for n in issue["signals"]["news"]]
    assert urls == ["https://news.example.test/a/1", "https://news.example.test/old"]


def test_monthly_write_replaces_same_month_topic_and_orders_index(tmp_path: pathlib.Path) -> None:
    """write_monthly 는 <달>/<주제>.json 을 쓰고, 색인은 최신 달이 앞, 같은 달은 주제 순서."""
    cache = tmp_path / "cache"
    path = write_monthly(_issue("2026-11", "hiking", "t0"), cache)
    assert path == cache / "reports" / "monthly" / "2026-11" / "hiking.json"
    write_monthly(_issue("2026-12", "gadgets", "t1", "스마트 기기"), cache)
    write_monthly(_issue("2026-12", "hiking", "t2"), cache)
    write_monthly(_issue("2026-12", "hiking", "t3"), cache)
    index = json.loads((cache / "reports" / "monthly" / "index.json").read_text(encoding="utf-8"))
    rows = index["issues"]
    assert len(rows) == 3
    assert [row["month"] for row in rows] == ["2026-12", "2026-12", "2026-11"]
    hiking_row = next(row for row in rows if row["month"] == "2026-12" and row["topic"] == "hiking")
    assert hiking_row["title"] == "t3"
    assert hiking_row["name"] == "등산"
    topic_order = list(json.loads(report.TOPICS_PATH.read_text(encoding="utf-8")).keys())
    december = [row["topic"] for row in rows if row["month"] == "2026-12"]
    assert december == sorted(december, key=topic_order.index)


def test_monthly_cli_writes_issue_and_rejects_week_mix(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """CLI --month 는 주제마다 월간호를 쓰고, --week 와 같이 주면 오류다."""
    cache = tmp_path / "cache"
    _cache(tmp_path)
    _store(cache).close()
    monkeypatch.setenv("YTS_CACHE_DIR", str(cache))
    assert report.main(["--month", "2026-12", "--topics", "hiking", "--test"]) == 0
    path = cache / "reports" / "monthly" / "2026-12" / "hiking.json"
    assert json.loads(path.read_text(encoding="utf-8"))["title"] == "등산 · 2026년 12월호(시험)"
    assert "2026-12" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        report.main(["--month", "2026-12", "--week", WEEK])
