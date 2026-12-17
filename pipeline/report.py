"""주간 리포트 자료 만들기 (T7-8, F17) — CACHE/reports/<주>.json 과 index.json.

입력: 화제 · 소재 묶음(CACHE/buzz) · 영상 요약(CACHE/summaries) · 이번 주 처음 잡힌 채널(저장소) ·
네이버 검색어 흐름(CACHE/radar/<날짜>/naver_*.json) · 뉴스(CACHE/news). 네트워크 호출은 없다.
숫자(조회수 · 구독자 · 순위 · 평균 · 합계)는 싣지 않는다(수락 전 모드, D25 · D46).
웹 자료 폴더로의 복사는 export_site.py 가 한다.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Final

from pipeline.buzz import load_summaries
from pipeline.paths import cache_dir
from pipeline.snapshot import ranking_kwargs, ranking_table
from pipeline.store import Store

ROOT: Final[Path] = Path(__file__).resolve().parents[1]
TOPICS_PATH: Final[Path] = ROOT / "config" / "topics.json"
RADAR_PATH: Final[Path] = ROOT / "config" / "radar.json"
NOTE: Final[str] = (
    "AI로 요약 · 묶음을 쓰고 원문 범위 안에서 검사한 글입니다. "
    "순위 · 성장 점수는 수락 전이라 싣지 않습니다."
)
PROJECT_ROOT: Final = Path(__file__).resolve().parents[1]
NEW_CHANNEL_MAX: Final[int] = 8
NEWS_MAX: Final[int] = 6
CLUSTER_MAX: Final[int] = 4
NAVER_POINTS: Final[int] = 12
NAVER_SOURCE: Final[str] = "네이버 데이터랩 검색어 트렌드"
ORDINALS: Final[tuple[str, ...]] = ("첫째", "둘째", "셋째", "넷째", "다섯째")
WATCH_URL: Final[str] = "https://www.youtube.com/watch?v="


def parse_week(week: str) -> tuple[dt.date, dt.date]:
    """ISO 주 문자열(예: 2026-W51)을 월요일 · 일요일 날짜로 바꾼다.

    Args:
        week: "YYYY-Www" 형식.

    Returns:
        (월요일, 일요일).

    Raises:
        ValueError: 형식이 틀렸을 때.
    """
    year_text, _, rest = week.partition("-W")
    monday = dt.date.fromisocalendar(int(year_text), int(rest), 1)
    return monday, monday + dt.timedelta(days=6)


def default_week(today: dt.date) -> str:
    """기본 주: 어제가 속한 ISO 주(월요일 아침에도 지난주를 싣는다)."""
    year, week, _ = (today - dt.timedelta(days=1)).isocalendar()
    return f"{year}-W{week:02d}"


def week_title(monday: dt.date) -> str:
    """리포트 제목: 「채널 레이더 주간 · 12월 셋째 주」. 주의 목요일이 속한 달·주차로 쓴다."""
    thursday = monday + dt.timedelta(days=3)
    return f"채널 레이더 주간 · {thursday.month}월 {ORDINALS[(thursday.day - 1) // 7]} 주"


def video_ref(video_id: str, summaries: dict[str, dict[str, Any]], store: Store) -> dict[str, str] | None:
    """요약 파일 한 줄을 VideoRef(계약 §2)로 바꾼다. 요약 줄이 없으면 None."""
    entry = summaries.get(video_id)
    if entry is None:
        return None
    cid = str(entry.get("channel_id", ""))
    info = store.channel_info(cid)
    return {
        "video_id": video_id,
        "title": str(entry.get("title", "")),
        "channel_id": cid,
        "channel_title": "" if info is None else str(info["title"]),
        "summary": str(entry.get("summary", "")),
        "url": WATCH_URL + video_id,
    }


def _refs(ids: Sequence[str], summaries: dict[str, dict[str, Any]], store: Store) -> list[dict[str, str]]:
    """영상 id 목록 → VideoRef 목록(요약 줄이 없는 id 는 뺀다)."""
    refs = [video_ref(str(v), summaries, store) for v in ids]
    return [ref for ref in refs if ref is not None]


def site_topic_ids(store: Store, topic: str) -> set[str]:
    """사이트 주제 화면에 실리는 채널 id — export_site 와 같은 기준(적합도 · 주제 아님 · 차단 제외)."""
    topics = json.loads((PROJECT_ROOT / "config" / "topics.json").read_text(encoding="utf-8"))
    rows = ranking_table(topic, store, **ranking_kwargs(topics[topic]))
    return {
        str(r["channel_id"])
        for r in rows
        if r["dropped"] is None and not store.is_blocked(str(r["channel_id"]))
    }


def new_channels(
    store: Store, topic: str, start: dt.date, end: dt.date, allowed: set[str] | None = None
) -> list[dict[str, str]]:
    """기간 안에 처음 잡힌 채널 중 이 주제에 연결된 것(차단 제외, 최근 순, 최대 8).

    allowed 가 주어지면 그 안의 채널만 남긴다(사이트 주제 화면과 같은 기준 — 확인 전 후보 · 주제 아님 제외).
    주제 추적을 이 기간에 시작했으면(첫 회) 빈 목록이다.

    Args:
        store: 저장소.
        topic: 주제 키.
        start: 기간 시작(포함).
        end: 기간 끝(포함).

    Returns:
        {"channel_id", "title", "avatar_url"} 목록.
    """
    # 첫 회: 주제 추적을 이 기간에 시작했으면 모든 채널이 「새로」가 되므로 비운다.
    earliest = store._conn.execute(
        "SELECT MIN(substr(c.first_seen, 1, 10)) FROM channels c "
        "JOIN channel_topics t ON t.channel_id = c.channel_id WHERE t.topic = ?",
        (topic,),
    ).fetchone()[0]
    if earliest is not None and str(earliest) >= start.isoformat():
        return []
    rows = store._conn.execute(
        "SELECT c.channel_id, c.title FROM channels c "
        "JOIN channel_topics t ON t.channel_id = c.channel_id "
        "WHERE t.topic = ? AND substr(c.first_seen, 1, 10) BETWEEN ? AND ? "
        "AND c.channel_id NOT IN (SELECT channel_id FROM blocklist) "
        "ORDER BY c.first_seen DESC, c.channel_id",
        (topic, start.isoformat(), end.isoformat()),
    ).fetchall()
    if allowed is not None:
        rows = [r for r in rows if str(r[0]) in allowed]
    rows = rows[:NEW_CHANNEL_MAX]
    return [
        {"channel_id": str(cid), "title": str(title), "avatar_url": store.avatar_url(str(cid))}
        for cid, title in rows
    ]


def latest_radar_dir(cache: Path) -> Path | None:
    """네이버 원본 응답(naver_*.json)이 있는 가장 최근 날짜 폴더."""
    root = cache / "radar"
    if not root.is_dir():
        return None
    dated = sorted(p for p in root.iterdir() if p.is_dir() and any(p.glob("naver_*.json")))
    return dated[-1] if dated else None


def naver_signal(topic: str, cache: Path) -> dict[str, Any] | None:
    """주제의 네이버 검색어 흐름 최근 12주(점). 자료가 없으면 None.

    Args:
        topic: 주제 키(config/radar.json 의 topics 키와 같다).
        cache: 자료 폴더.

    Returns:
        {"source", "keyword", "points": [[기간, 값], …]} 또는 None.
    """
    radar = json.loads(RADAR_PATH.read_text(encoding="utf-8")).get("topics", {})
    keywords = radar.get(topic, {}).get("naver_keywords", [])
    folder = latest_radar_dir(cache)
    if not keywords or folder is None:
        return None
    for path in sorted(folder.glob("naver_*.json")):
        response = json.loads(path.read_text(encoding="utf-8"))
        for result in response.get("results", []):
            if result.get("title") != topic:
                continue
            points = [[str(p["period"]), float(p["ratio"])] for p in result.get("data", [])]
            return {"source": NAVER_SOURCE, "keyword": str(keywords[0]), "points": points[-NAVER_POINTS:]}
    return None


def news_signal(topic: str, week: str, cache: Path) -> list[dict[str, str]]:
    """뉴스 파일의 기사(최대 6건). 파일이 없으면 빈 목록."""
    path = cache / "news" / f"{topic}-{week}.json"
    if not path.is_file():
        return []
    items = json.loads(path.read_text(encoding="utf-8")).get("items", [])
    keys = ("title", "url", "source", "published")
    return [{key: str(item[key]) for key in keys} for item in items[:NEWS_MAX]]


def build_topic(
    topic: str,
    name: str,
    week: str,
    period: tuple[dt.date, dt.date],
    store: Store,
    cache: Path,
) -> dict[str, Any]:
    """주제 한 개의 리포트 항목(계약 §2)을 만든다."""
    summaries = load_summaries(cache, topic)
    buzz_path = cache / "buzz" / f"{topic}-{week}.json"
    buzz_data: dict[str, Any] = {}
    if buzz_path.is_file():
        buzz_data = json.loads(buzz_path.read_text(encoding="utf-8"))
    buzz_obj = buzz_data.get("buzz")
    buzz: dict[str, Any] | None = None
    if isinstance(buzz_obj, dict):
        buzz = {
            "text": str(buzz_obj.get("text", "")),
            "videos": _refs(buzz_obj.get("video_ids", []), summaries, store),
        }
    clusters = [
        {
            "label": str(c["label"]),
            "summary": str(c["summary"]),
            "videos": _refs(c.get("video_ids", []), summaries, store),
        }
        for c in buzz_data.get("clusters", [])[:CLUSTER_MAX]
    ]
    return {
        "key": topic,
        "name": name,
        "buzz": buzz,
        "clusters": clusters,
        "new_channels": new_channels(store, topic, period[0], period[1], site_topic_ids(store, topic)),
        "signals": {
            "naver": naver_signal(topic, cache),
            "news": news_signal(topic, week, cache),
        },
        "growth": None,
    }


def build_report(
    week: str,
    topics: Sequence[str],
    store: Store,
    cache: Path,
    today: dt.date | None = None,
) -> dict[str, Any]:
    """한 주의 리포트 자료 사전을 만든다(계약 §2, 숫자 없음).

    Args:
        week: ISO 주 문자열.
        topics: 주제 키 목록(config/topics.json 순서).
        store: 저장소.
        cache: 자료 폴더(CACHE).
        today: 발행일. None 이면 오늘.

    Returns:
        리포트 자료 사전.
    """
    monday, sunday = parse_week(week)
    names: dict[str, Any] = json.loads(TOPICS_PATH.read_text(encoding="utf-8"))
    published = today or dt.date.today()
    return {
        "week": week,
        "title": week_title(monday),
        "published": published.isoformat(),
        "period": {"start": monday.isoformat(), "end": sunday.isoformat()},
        "note": NOTE,
        "topics": [
            build_topic(key, str(names.get(key, {}).get("label", key)), week, (monday, sunday), store, cache)
            for key in topics
        ],
    }


def update_index(report: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    """reports/index.json 에 이 주를 넣는다(같은 주는 바꾸고, 최신 주가 앞에 온다)."""
    path = out_dir / "index.json"
    index: dict[str, Any] = {"reports": []}
    if path.is_file():
        index = json.loads(path.read_text(encoding="utf-8"))
    entry = {
        "week": report["week"],
        "title": report["title"],
        "published": report["published"],
        "topics": [t["key"] for t in report["topics"]],
    }
    rows = [row for row in index.get("reports", []) if row.get("week") != report["week"]]
    rows.append(entry)
    rows.sort(key=lambda row: str(row["week"]), reverse=True)
    index = {"reports": rows}
    path.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    return index


def write_report(report: dict[str, Any], cache: Path) -> Path:
    """CACHE/reports/<주>.json 을 쓰고 index.json 을 갱신한다. 쓴 파일 경로를 돌려준다."""
    out_dir = cache / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{report['week']}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    update_index(report, out_dir)
    return path



MONTH_PATTERN: Final[re.Pattern[str]] = re.compile(r"(\d{4})-(\d{2})")
MONTHLY_DIR: Final[str] = "monthly"
MONTHLY_NEWS_MAX: Final[int] = 10


def parse_month(month: str) -> tuple[dt.date, dt.date]:
    """달 문자열(YYYY-MM)을 달의 첫날 · 마지막 날로 바꾼다.

    Args:
        month: "YYYY-MM" 형식.

    Returns:
        (첫날, 마지막 날).

    Raises:
        ValueError: 형식이 틀렸거나 없는 달일 때.
    """
    match = MONTH_PATTERN.fullmatch(month)
    if match is None:
        raise ValueError(f"달 형식이 아니다(예: 2027-01): {month}")
    year, mon = int(match.group(1)), int(match.group(2))
    first = dt.date(year, mon, 1)
    next_first = dt.date(year + (mon == 12), mon % 12 + 1, 1)
    return first, next_first - dt.timedelta(days=1)


def weeks_in_month(month: str) -> list[str]:
    """ISO 주의 목요일이 그 달에 있는 주들(오래된 주가 앞). 예: 2026-12 → 2026-W49 … 2026-W53."""
    start, end = parse_month(month)
    weeks: list[str] = []
    day = start
    while day <= end:
        if day.weekday() == 3:  # 목요일
            year, week, _ = day.isocalendar()
            weeks.append(f"{year}-W{week:02d}")
        day += dt.timedelta(days=1)
    return weeks


def month_title(month: str, name: str, test: bool = False) -> str:
    """월간호 제목: 「등산 · 2027년 1월호」. 시험호는 뒤에 (시험)을 붙인다."""
    start, _ = parse_month(month)
    suffix = "(시험)" if test else ""
    return f"{name} · {start.year}년 {start.month}월호{suffix}"


def _week_buzz_and_clusters(
    topic: str, week: str, summaries: dict[str, dict[str, Any]], store: Store, cache: Path
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """주 한 개의 화제(buzz)와 소재 묶음(clusters) — build_topic 과 같은 방식으로 VideoRef 화."""
    buzz_path = cache / "buzz" / f"{topic}-{week}.json"
    buzz_data: dict[str, Any] = {}
    if buzz_path.is_file():
        buzz_data = json.loads(buzz_path.read_text(encoding="utf-8"))
    buzz_obj = buzz_data.get("buzz")
    buzz: dict[str, Any] | None = None
    if isinstance(buzz_obj, dict):
        buzz = {
            "text": str(buzz_obj.get("text", "")),
            "videos": _refs(buzz_obj.get("video_ids", []), summaries, store),
        }
    clusters = [
        {
            "label": str(c["label"]),
            "summary": str(c["summary"]),
            "videos": _refs(c.get("video_ids", []), summaries, store),
        }
        for c in buzz_data.get("clusters", [])[:CLUSTER_MAX]
    ]
    return buzz, clusters


def build_monthly(
    month: str,
    topic: str,
    store: Store,
    cache: Path,
    today: dt.date | None = None,
    test: bool = False,
) -> dict[str, Any]:
    """주제 한 개의 월간호 자료 사전을 만든다(계약 MonthlyIssue, 숫자 없음).

    Args:
        month: "YYYY-MM".
        topic: 주제 키.
        store: 저장소.
        cache: 자료 폴더(CACHE).
        today: 발행일. None 이면 오늘.
        test: 시험호면 True(제목에 (시험)).

    Returns:
        월간호 자료 사전.
    """
    start, end = parse_month(month)
    names: dict[str, Any] = json.loads(TOPICS_PATH.read_text(encoding="utf-8"))
    name = str(names.get(topic, {}).get("label", topic))
    summaries = load_summaries(cache, topic)
    weeks: list[dict[str, Any]] = []
    news: list[dict[str, str]] = []
    month_weeks = weeks_in_month(month)
    for week in month_weeks:
        buzz, clusters = _week_buzz_and_clusters(topic, week, summaries, store, cache)
        if (cache / "buzz" / f"{topic}-{week}.json").is_file():
            weeks.append({"week": week, "buzz": buzz, "clusters": clusters})
        news.extend(news_signal(topic, week, cache))
    seen: set[str] = set()
    unique_news: list[dict[str, str]] = []
    for item in sorted(news, key=lambda n: n["published"], reverse=True):
        if item["url"] in seen:
            continue
        seen.add(item["url"])
        unique_news.append(item)
    published = today or dt.date.today()
    return {
        "schema": "monthly/1",
        "month": month,
        "topic": {"key": topic, "name": name},
        "title": month_title(month, name, test),
        "test": test,
        "published": published.isoformat(),
        "period": {"start": start.isoformat(), "end": end.isoformat()},
        "note": NOTE,
        "weeks": weeks,
        "new_channels": new_channels(store, topic, start, end, site_topic_ids(store, topic)),
        "signals": {
            "naver": naver_signal(topic, cache),
            "news": unique_news[:MONTHLY_NEWS_MAX],
        },
        "growth": None,
    }


def update_monthly_index(issue: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    """monthly/index.json 에 이 호를 넣는다(같은 달·주제는 바꾸고, 최신 달이 앞, 같은 달은 주제 순서)."""
    path = out_dir / "index.json"
    index: dict[str, Any] = {"issues": []}
    if path.is_file():
        index = json.loads(path.read_text(encoding="utf-8"))
    topic = issue["topic"]
    entry = {
        "month": issue["month"],
        "topic": topic["key"],
        "name": topic["name"],
        "title": issue["title"],
        "published": issue["published"],
        "test": issue["test"],
    }
    rows = [
        row
        for row in index.get("issues", [])
        if not (row.get("month") == issue["month"] and row.get("topic") == topic["key"])
    ]
    rows.append(entry)
    order: list[str] = list(json.loads(TOPICS_PATH.read_text(encoding="utf-8")).keys())
    rank = {key: i for i, key in enumerate(order)}
    rows.sort(key=lambda row: rank.get(str(row["topic"]), len(order)))
    rows.sort(key=lambda row: str(row["month"]), reverse=True)
    index = {"issues": rows}
    path.write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    return index


def write_monthly(issue: dict[str, Any], cache: Path) -> Path:
    """CACHE/reports/monthly/<달>/<주제>.json 을 쓰고 색인을 갱신한다. 쓴 파일 경로를 돌려준다."""
    out_dir = cache / "reports" / MONTHLY_DIR
    month_dir = out_dir / str(issue["month"])
    month_dir.mkdir(parents=True, exist_ok=True)
    path = month_dir / f"{issue['topic']['key']}.json"
    path.write_text(json.dumps(issue, ensure_ascii=False, indent=1), encoding="utf-8")
    update_monthly_index(issue, out_dir)
    return path


def main(argv: Sequence[str] | None = None) -> int:
    """CLI: python -m pipeline.report [--week 2026-W51 | --month 2027-01 [--test]]. 네트워크 호출은 없다.

    Args:
        argv: 명령줄 인자. None 이면 sys.argv.

    Returns:
        0 성공.
    """
    parser = argparse.ArgumentParser(description="주간 리포트 · 월간호 자료 만들기(네트워크 호출 없음)")
    parser.add_argument("--week", default=None, help="ISO 주(예: 2026-W51). 없으면 어제가 속한 주")
    parser.add_argument("--month", default=None, help="월간호 달(YYYY-MM, 예: 2027-01)")
    parser.add_argument("--test", action="store_true", help="월간호를 시험호로 표시(제목에 (시험))")
    parser.add_argument(
        "--topics", default=None, help="쉼표로 구분한 주제 키. 없으면 config/topics.json 전체"
    )
    args = parser.parse_args(argv)
    if args.month and args.week:
        parser.error("--month 와 --week 는 같이 쓸 수 없다")
    today = dt.date.today()
    if args.topics:
        topics = [key.strip() for key in args.topics.split(",") if key.strip()]
    else:
        topics = list(json.loads(TOPICS_PATH.read_text(encoding="utf-8")).keys())
    cache = cache_dir()
    if args.month:
        try:
            parse_month(args.month)
        except ValueError as err:
            parser.error(str(err))
        with Store(cache / "db.sqlite") as store:
            for key in topics:
                issue = build_monthly(args.month, key, store, cache, today=today, test=args.test)
                path = write_monthly(issue, cache)
                print(
                    f"{key}: 주 {len(issue['weeks'])} · 새 채널 {len(issue['new_channels'])} · "
                    f"뉴스 {len(issue['signals']['news'])}"
                )
                print(f"월간호 {args.month} {key} → {path}")
        return 0
    week = args.week or default_week(today)
    with Store(cache / "db.sqlite") as store:
        report = build_report(week, topics, store, cache, today=today)
    path = write_report(report, cache)
    for topic in report["topics"]:
        print(
            f"{topic['key']}: 화제 {'있음' if topic['buzz'] else '없음'} · "
            f"묶음 {len(topic['clusters'])} · 새 채널 {len(topic['new_channels'])} · "
            f"뉴스 {len(topic['signals']['news'])}"
        )
    print(f"리포트 {report['week']} → {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
