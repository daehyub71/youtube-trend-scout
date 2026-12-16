"""주제 레이더 (T6-3 · T6-4) — 네이버 검색어 흐름 · 구글 흐름 · 공급 · 편 성과를 주제 점수로 묶는다.

점수와 순위는 코드가 낸다. 각 성분을 주제끼리 순위 점수(0~1)로 바꾼 뒤 가중합한다.
값은 상대 지수라 호출끼리 직접 비교하지 않는다(네이버는 묶음마다 기준 주제로 맞춘다).

CLI:
    python -m pipeline.radar run [--skip-google] [--skip-supply] [--date YYYY-MM-DD]
    python -m pipeline.radar record-result --episode KEY --video VIDEO_ID
"""

from __future__ import annotations

import argparse
import json
import random
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from statistics import mean
from typing import Any
from urllib.parse import quote

from pipeline.api.quota import QuotaExceeded, load_budget, save_budget
from pipeline.api.youtube import YouTubeApiError, YouTubeClient
from pipeline.env import load_env
from pipeline.naver_trend import (
    HubApiError,
    Opener,
    batch_groups,
    make_batches,
    search_trend,
    series_by_topic,
    week_window,
)
from pipeline.paths import cache_dir
from pipeline.store import Store

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = PROJECT_ROOT / "config"
GOOGLE_EXPLORE_URL = (
    "https://trends.google.co.kr/trends/explore?date=today%203-m&geo=KR&gprop=youtube&hl=ko&q="
)
SUPPLY_WINDOW_DAYS = 90
RISING_ROWS_SHOWN = 5
COMPONENTS: dict[str, str] = {
    "naver_momentum": "네이버 흐름",
    "naver_yoy": "작년 대비",
    "google_momentum": "구글 흐름",
    "naver_level": "수준",
    "supply": "공급",
}


def window_ratio(series: Sequence[float], recent: int, prior: int) -> float | None:
    """마지막 recent 개 평균 ÷ 그 앞 prior 개 평균.

    Args:
        series: 오래된 것부터의 값 목록.
        recent: 최근 구간 길이.
        prior: 비교할 앞 구간 길이.

    Returns:
        비율. 길이가 모자라거나 앞 평균이 0 이면 None.
    """
    if len(series) < recent + prior:
        return None
    last = list(series[-recent:])
    before = list(series[-(recent + prior) : -recent])
    base = mean(before)
    if base == 0:
        return None
    return mean(last) / base


def yoy_ratio(series: Sequence[float], recent: int = 4, year: int = 52) -> float | None:
    """마지막 recent 주 평균 ÷ 52주 앞의 같은 recent 주 평균.

    Args:
        series: 오래된 것부터의 주간 값.
        recent: 최근 주 수.
        year: 몇 주 앞으로 갈지.

    Returns:
        비율. 길이가 모자라거나 기준 평균이 0 이면 None.
    """
    if len(series) < year + recent:
        return None
    last = list(series[-recent:])
    prior = list(series[-(year + recent) : -year])
    base = mean(prior)
    if base == 0:
        return None
    return mean(last) / base


def level_ratio(topic: Sequence[float], anchor: Sequence[float], recent: int = 4) -> float | None:
    """주제의 최근 recent 주 평균 ÷ 기준 주제의 최근 recent 주 평균.

    Args:
        topic: 주제 값 목록.
        anchor: 같은 묶음의 기준 주제 값 목록.
        recent: 최근 주 수.

    Returns:
        비율. 길이가 모자라거나 기준 평균이 0 이면 None.
    """
    if len(topic) < recent or len(anchor) < recent:
        return None
    base = mean(anchor[-recent:])
    if base == 0:
        return None
    return mean(topic[-recent:]) / base


def google_momentum_from(series: Sequence[float], prev_period_pct: int | None) -> float | None:
    """구글 흐름 값. 주간 값이 있으면 28주 대 직전 62주, 없으면 「이전 3개월 대비」 변화율을 쓴다.

    Args:
        series: 구글 트렌드 일별 값(오래된 것부터). 빈 목록이면 전기간 변화율을 쓴다.
        prev_period_pct: 「이전 3개월 대비」 변화율(%).

    Returns:
        비율(1.0 = 변화 없음). 자료가 없으면 None.
    """
    if series:
        return window_ratio(series, 28, 62)
    if prev_period_pct is not None:
        return 1 + prev_period_pct / 100
    return None


def rank01(values: dict[str, float | None]) -> dict[str, float]:
    """None 이 아닌 값을 오름차순 순위로 0~1 점수로 바꾼다.

    최하는 0, 최고는 1. 같은 값은 평균 순위를 받는다. 값이 하나면 1.0.

    Args:
        values: 주제 키 → 값(None 은 제외).

    Returns:
        주제 키 → 순위 점수. None 이었던 키는 없다.
    """
    present = sorted(((key, val) for key, val in values.items() if val is not None), key=lambda kv: kv[1] or 0.0)
    n = len(present)
    if n == 0:
        return {}
    if n == 1:
        return {present[0][0]: 1.0}
    out: dict[str, float] = {}
    i = 0
    while i < n:
        j = i
        while j + 1 < n and present[j + 1][1] == present[i][1]:
            j += 1
        avg_pos = (i + j) / 2
        for k in range(i, j + 1):
            out[present[k][0]] = avg_pos / (n - 1)
        i = j + 1
    return out


@dataclass
class TopicSignals:
    """주제 하나의 성분 값과 부가 자료.

    Attributes:
        key: 주제 키.
        label: 화면에 보일 이름.
        naver_momentum: 네이버 최근 4주 대 직전 8주 비율.
        naver_yoy: 네이버 최근 4주 대 작년 같은 4주 비율.
        naver_level: 기준 주제(등산=1) 대비 수준.
        google_momentum: 구글 흐름 비율.
        supply: 최근 90일 올라온 구독자 기준 이상 채널 수. 측정 안 했으면 None.
        rising_queries: 급상승 관련 검색어 목록(text · change_pct · breakout).
        rising_topics: 급상승 관련 주제 목록.
        episodes: 이 주제의 편 키 목록.
        result_views: 이 주제 편의 최신 조회수.
        google_breakout: 구글 화면이 「급등」(검색량 적음)이었으면 True. 이때 흐름 값은 None.
    """

    key: str
    label: str
    naver_momentum: float | None
    naver_yoy: float | None
    naver_level: float | None
    google_momentum: float | None
    supply: int | None
    rising_queries: list[dict[str, Any]]
    rising_topics: list[dict[str, Any]]
    episodes: list[str]
    result_views: int | None
    google_breakout: bool = False


def score_topics(
    signals: list[TopicSignals], weights: dict[str, int], supply_need: int
) -> list[dict[str, Any]]:
    """주제별 점수를 낸다. 성분마다 순위 점수를 구해 가중합하고 점수 내림차순으로 정렬한다.

    Args:
        signals: 주제 신호 목록.
        weights: 성분 이름 → 가중치.
        supply_need: 예상 후보 채널 기준. 이보다 적으면 「후보 부족」.

    Returns:
        주제 행 목록(key · label · score · components · flags · episodes · result_views ·
        rising_queries · rising_topics).
    """
    raw: dict[str, dict[str, float | None]] = {
        name: {s.key: getattr(s, name) for s in signals} for name in COMPONENTS
    }
    ranks = {name: rank01(raw[name]) for name in COMPONENTS}
    rows: list[dict[str, Any]] = []
    for s in signals:
        total = 0.0
        comps: dict[str, dict[str, Any]] = {}
        for name in COMPONENTS:
            position = ranks[name].get(s.key)
            total += weights.get(name, 0) * (position if position is not None else 0.0)
            comps[name] = {"value": raw[name][s.key], "rank01": position}
        flags: list[str] = []
        if s.supply is None:
            flags.append("미측정")
        elif s.supply < supply_need:
            flags.append("후보 부족")
        for name, label in COMPONENTS.items():
            if name == "supply" or raw[name][s.key] is not None:
                continue
            if name == "google_momentum" and s.google_breakout:
                continue
            flags.append(f"{label} 없음")
        if s.google_breakout:
            flags.append("구글 급등(검색량 적음)")
        rows.append(
            {
                "key": s.key,
                "label": s.label,
                "score": round(total, 1),
                "components": comps,
                "flags": flags,
                "episodes": list(s.episodes),
                "result_views": s.result_views,
                "rising_queries": list(s.rising_queries),
                "rising_topics": list(s.rising_topics),
            }
        )
    rows.sort(key=lambda r: (-r["score"], r["key"]))
    return rows


def _fmt_ratio(value: object) -> str:
    """비율을 ×1.23 모양으로. 없으면 -."""
    return f"×{float(value):.2f}" if isinstance(value, int | float) else "-"


def _fmt_rising(item: dict[str, Any]) -> str:
    """급상승 검색어 한 줄의 수치 부분."""
    if item.get("breakout"):
        return "급등"
    pct = item.get("change_pct")
    return f"{pct:+d}%" if isinstance(pct, int) else "수치 없음"


def render_markdown(rows: list[dict[str, Any]], meta: dict[str, Any]) -> str:
    """주제 레이더 보고서(한국어 마크다운)를 만든다.

    Args:
        rows: score_topics 결과(google_term 이 있으면 구글 트렌드 주소를 붙인다).
        meta: 집계 시각(asof) 등 부가 정보.

    Returns:
        마크다운 본문.
    """
    lines = [
        "# 주제 레이더",
        "",
        f"- 집계 시각: {meta.get('asof', '-')}",
        "- 출처: 네이버 데이터랩 검색어 트렌드(NAVER API HUB) · Google 트렌드 유튜브 검색",
        "- 「상대 지수」: 흐름 · 수준 값은 같은 호출 안에서 최댓값 100 기준 상대값이라 절댓값이 아니다.",
        "  점수는 주제끼리 순위(0~1)를 성분 가중치로 합친 값이다.",
        "",
        "| 순위 | 주제 | 점수 | 네이버 흐름 | 작년 대비 | 구글 흐름 | 수준(등산=1) | 예상 후보 채널 | 표시 | 낸 편 |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for pos, row in enumerate(rows, start=1):
        comps = row["components"]
        supply = comps["supply"]["value"]
        lines.append(
            "| {pos} | {label} | {score:.1f} | {nm} | {yoy} | {gm} | {lv} | {sup} | {flags} | {eps} |".format(
                pos=pos,
                label=row["label"],
                score=row["score"],
                nm=_fmt_ratio(comps["naver_momentum"]["value"]),
                yoy=_fmt_ratio(comps["naver_yoy"]["value"]),
                gm=_fmt_ratio(comps["google_momentum"]["value"]),
                lv=_fmt_ratio(comps["naver_level"]["value"]),
                sup=supply if isinstance(supply, int) else "-",
                flags=", ".join(row["flags"]) or "-",
                eps=", ".join(row["episodes"]) or "-",
            )
        )
    lines += ["", "## 새 주제 단서", ""]
    for row in rows:
        lines.append(f"### {row['label']}")
        queries = row["rising_queries"][:RISING_ROWS_SHOWN]
        if queries:
            for item in queries:
                lines.append(f"- {item['text']} · {_fmt_rising(item)}")
        else:
            lines.append("- 단서 없음")
        term = row.get("google_term")
        if term:
            lines.append(f"- 구글 트렌드: {GOOGLE_EXPLORE_URL}{quote(term)}")
        lines.append("")
    return "\n".join(lines)


def _iso(moment: datetime) -> str:
    """UTC ISO 8601 (…Z) 문자열로 바꾼다."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_config(name: str) -> dict[str, Any]:
    """config 폴더의 JSON 파일을 읽는다."""
    data: dict[str, Any] = json.loads((CONFIG_DIR / name).read_text(encoding="utf-8"))
    return data


def naver_signals(
    topics: dict[str, list[str]],
    anchor: str,
    weeks: int,
    today: date,
    client_id: str,
    client_secret: str,
    out_dir: Path,
    opener: Opener | None = None,
) -> dict[str, dict[str, float | None]]:
    """네이버 검색어 흐름(흐름 · 작년 대비 · 수준)을 주제별로 받는다.

    묶음마다 원본 응답을 out_dir/naver_<n>.json 에 저장한다. 실패한 묶음의 주제는 None.

    Args:
        topics: 주제 키 → 네이버 검색어 목록.
        anchor: 기준 주제 키.
        weeks: 받을 주 수.
        today: 기준 날짜.
        client_id: NAVER API HUB 키 ID.
        client_secret: NAVER API HUB 키 시크릿.
        out_dir: 원본 응답을 둘 폴더.
        opener: 요청 함수(테스트용). None 이면 실제 호출.

    Returns:
        주제 키 → {naver_momentum, naver_yoy, naver_level}.
    """
    start, end = week_window(today, weeks)
    result: dict[str, dict[str, float | None]] = {}
    for number, batch in enumerate(make_batches(topics, anchor), start=1):
        try:
            resp = search_trend(client_id, client_secret, start, end, batch_groups(batch),
                                opener=opener)
        except HubApiError as exc:
            print(f"네이버 묶음 {number} 실패 (HTTP {exc.status})")
            for key in batch:
                result[key] = {"naver_momentum": None, "naver_yoy": None, "naver_level": None}
            continue
        (out_dir / f"naver_{number}.json").write_text(
            json.dumps(resp, ensure_ascii=False), encoding="utf-8"
        )
        series = series_by_topic(resp)
        anchor_series = series.get(anchor, [])
        for key in batch:
            values = series.get(key, [])
            result[key] = {
                "naver_momentum": window_ratio(values, 4, 8),
                "naver_yoy": yoy_ratio(values, 4, 52),
                "naver_level": level_ratio(values, anchor_series, 4),
            }
    return result


def _rising_dict(item: Any) -> dict[str, Any]:
    """구글 급상승 항목을 보고서용 사전으로 바꾼다."""
    return {"text": item.text, "change_pct": item.change_pct, "breakout": item.breakout}


def google_signals(
    terms: dict[str, str],
    raw_dir: Path,
    *,
    pause: tuple[float, float] = (10.0, 20.0),
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, dict[str, Any]]:
    """구글 트렌드 흐름과 급상승 단서를 주제별로 받는다. 주제 사이에 쉰다.

    Args:
        terms: 주제 키 → 구글 검색어.
        raw_dir: 원본 화면 자료를 둘 폴더.
        pause: 주제 사이 쉬는 시간 범위(초).
        sleep: 쉬는 함수(테스트용).

    Returns:
        주제 키 → {google_momentum, rising_queries, rising_topics}. 실패한 주제는 값 None.
    """
    from pipeline.ego.trends import read_trends  # 다른 모듈과 함께 만드는 중이라 늦게 가져온다

    raw_dir.mkdir(parents=True, exist_ok=True)
    out: dict[str, dict[str, Any]] = {}
    for index, (key, term) in enumerate(terms.items()):
        if index:
            sleep(random.uniform(*pause))
        try:
            page = read_trends(term, raw_dir)
        except Exception as exc:  # noqa: BLE001 — 한 주제 실패는 세고 계속한다
            print(f"구글 {key} 실패 ({type(exc).__name__})")
            out[key] = {"google_momentum": None, "rising_queries": [], "rising_topics": []}
            continue
        breakout = page.prev_period_breakout
        out[key] = {
            "google_momentum": None
            if breakout
            else google_momentum_from(page.series, page.prev_period_pct),
            "google_breakout": breakout,
            "rising_queries": [_rising_dict(i) for i in page.rising_queries],
            "rising_topics": [_rising_dict(i) for i in page.rising_topics],
        }
    return out


def supply_counts(
    queries: dict[str, str], client: YouTubeClient, now_dt: datetime, min_subs: int
) -> dict[str, int | None]:
    """주제별로 최근 90일 영상을 올린 채널 중 구독자 기준 이상인 수를 센다.

    쿼터가 모자라면 거기서 멈추고, 남은 주제는 None 으로 둔다.

    Args:
        queries: 주제 키 → 공급 검색어.
        client: YouTube API 클라이언트.
        now_dt: 현재 시각(UTC).
        min_subs: 구독자 하한.

    Returns:
        주제 키 → 채널 수 또는 None.
    """
    published_after = _iso(now_dt - timedelta(days=SUPPLY_WINDOW_DAYS))
    out: dict[str, int | None] = {}
    for key, query in queries.items():
        out[key] = None
        try:
            ids = client.search_recent_video_channels(query, published_after, 50)
            stats = client.fetch_channels(ids) if ids else []
        except YouTubeApiError:
            continue
        except QuotaExceeded:
            break
        out[key] = sum(1 for s in stats if s.subscribers is not None and s.subscribers >= min_subs)
    return out


def build_signals(
    topics_cfg: dict[str, dict[str, Any]],
    labels: dict[str, str],
    naver: dict[str, dict[str, float | None]],
    google: dict[str, dict[str, Any]],
    supply: dict[str, int | None],
    episodes_by_topic: dict[str, list[str]],
    latest: dict[str, tuple[int, str, str]],
) -> list[TopicSignals]:
    """수집한 자료를 주제 신호 목록으로 모은다.

    Args:
        topics_cfg: radar.json 의 topics.
        labels: 주제 키 → 화면 이름.
        naver: naver_signals 결과.
        google: google_signals 결과(없으면 빈 사전).
        supply: supply_counts 결과(없으면 빈 사전).
        episodes_by_topic: 주제 키 → 편 키 목록.
        latest: 편 키 → (조회수, 기록 시각, 영상 id).

    Returns:
        주제 신호 목록(radar.json 순서).
    """
    signals: list[TopicSignals] = []
    for key in topics_cfg:
        n = naver.get(key, {})
        g = google.get(key, {})
        episodes = episodes_by_topic.get(key, [])
        signals.append(
            TopicSignals(
                key=key,
                label=labels.get(key, key),
                naver_momentum=n.get("naver_momentum"),
                naver_yoy=n.get("naver_yoy"),
                naver_level=n.get("naver_level"),
                google_momentum=g.get("google_momentum"),
                supply=supply.get(key),
                rising_queries=list(g.get("rising_queries", [])),
                rising_topics=list(g.get("rising_topics", [])),
                episodes=episodes,
                result_views=_latest_views(episodes, latest),
                google_breakout=bool(g.get("google_breakout", False)),
            )
        )
    return signals


def _latest_views(episodes: list[str], latest: dict[str, tuple[int, str, str]]) -> int | None:
    """주제의 편들 가운데 가장 최근에 기록한 조회수."""
    found = [latest[key] for key in episodes if key in latest]
    if not found:
        return None
    return max(found, key=lambda item: item[1])[0]


def _topic_labels() -> dict[str, str]:
    """topic_catalog.json 의 주제 키 → 이름."""
    return {t["key"]: t["label"] for t in _load_config("topic_catalog.json")["topics"]}


def _episodes_by_topic() -> dict[str, list[str]]:
    """episodes.json 을 주제 키 → 편 키 목록으로 바꾼다."""
    out: dict[str, list[str]] = {}
    for key, cfg in _load_config("episodes.json").items():
        out.setdefault(str(cfg["topic"]), []).append(key)
    return out


def _youtube_key() -> str:
    """.env 의 YouTube 키(값은 출력하지 않는다). 없으면 빈 문자열."""
    return load_env(PROJECT_ROOT / ".env").get("YOUTUBE_API_KEY", "")


def cmd_run(args: argparse.Namespace) -> int:
    """레이더 한 번을 돌려 report.json · report.md 를 쓴다.

    Args:
        args: run 하위 명령 인자.

    Returns:
        종료 코드.
    """
    today = date.fromisoformat(args.date) if args.date else date.today()
    now_dt = datetime.now(UTC)
    radar_cfg = _load_config("radar.json")
    topics_cfg: dict[str, dict[str, Any]] = radar_cfg["topics"]
    env = load_env(PROJECT_ROOT / ".env")
    client_id = env.get("NAVER_HUB_CLIENT_ID", "")
    client_secret = env.get("NAVER_HUB_CLIENT_SECRET", "")
    if not client_id or not client_secret:
        print("중단: .env 에 NAVER_HUB_CLIENT_ID · NAVER_HUB_CLIENT_SECRET 이 없다")
        return 1

    out_dir = cache_dir() / "radar" / today.isoformat()
    out_dir.mkdir(parents=True, exist_ok=True)
    weeks = int(radar_cfg["naver_weeks"])
    anchor = str(radar_cfg["anchor"])
    naver = naver_signals(
        {k: list(v["naver_keywords"]) for k, v in topics_cfg.items()},
        anchor, weeks, today, client_id, client_secret, out_dir,
    )
    google: dict[str, dict[str, Any]] = {}
    if not args.skip_google:
        google = google_signals(
            {k: str(v["google_term"]) for k, v in topics_cfg.items()}, out_dir / "google"
        )

    weights: dict[str, int] = radar_cfg["weights"]
    need = int(radar_cfg["supply_need"])
    labels = _topic_labels()
    episodes_by_topic = _episodes_by_topic()
    supply: dict[str, int | None] = {}
    with Store() as store:
        latest = store.latest_episode_results()
        base = build_signals(topics_cfg, labels, naver, google, {}, episodes_by_topic, latest)
        if not args.skip_supply:
            key = _youtube_key()
            if not key:
                print("공급 측정 건너뜀: .env 에 YOUTUBE_API_KEY 가 없다")
            else:
                top = [r["key"] for r in score_topics(base, weights, need)][
                    : int(radar_cfg["supply_top"])
                ]
                queries = {k: str(topics_cfg[k]["supply_query"]) for k in top}
                budget = load_budget(store, now_dt)
                client = YouTubeClient(key, budget)
                try:
                    supply = supply_counts(
                        queries, client, now_dt, int(radar_cfg["supply_min_subscribers"])
                    )
                finally:
                    save_budget(store, budget, now_dt)
                base = build_signals(
                    topics_cfg, labels, naver, google, supply, episodes_by_topic, latest
                )
        rows = score_topics(base, weights, need)
    for row in rows:
        row["google_term"] = topics_cfg[row["key"]]["google_term"]
    start, end = week_window(today, weeks)
    meta: dict[str, Any] = {
        "asof": _iso(now_dt),
        "date": today.isoformat(),
        "anchor": anchor,
        "naver_window": [start, end],
        "skipped": {"google": bool(args.skip_google), "supply": bool(args.skip_supply)},
    }
    (out_dir / "report.json").write_text(
        json.dumps({"meta": meta, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    md_path = out_dir / "report.md"
    md_path.write_text(render_markdown(rows, meta), encoding="utf-8")
    print(f"보고서: {md_path}")
    for pos, row in enumerate(rows[:5], start=1):
        print(f"{pos}. {row['label']} {row['score']:.1f}점 · {', '.join(row['flags']) or '-'}")
    return 0


def cmd_record(args: argparse.Namespace) -> int:
    """편 영상의 조회수를 받아 저장소에 기록한다(F33).

    Args:
        args: record-result 인자(episode · video).

    Returns:
        종료 코드.
    """
    if args.episode not in _load_config("episodes.json"):
        print("중단: 모르는 편 키다")
        return 1
    key = _youtube_key()
    if not key:
        print("중단: .env 에 YOUTUBE_API_KEY 가 없다")
        return 1
    now_dt = datetime.now(UTC)
    with Store() as store:
        budget = load_budget(store, now_dt)
        client = YouTubeClient(key, budget)
        try:
            videos = client.fetch_videos([args.video])
        except YouTubeApiError:
            print("중단: YouTube API 호출 실패")
            return 1
        finally:
            save_budget(store, budget, now_dt)
        if not videos:
            print("중단: 영상을 찾지 못했다")
            return 1
        store.record_episode_result(args.episode, args.video, videos[0].views, _iso(now_dt))
    print(f"기록: {args.episode} · {args.video} · 조회수 {videos[0].views}")
    return 0


def main(argv: list[str] | None = None) -> int:
    """주제 레이더 CLI.

    Args:
        argv: 명령줄 인자. None 이면 sys.argv.

    Returns:
        종료 코드.
    """
    parser = argparse.ArgumentParser(description="주제 레이더")
    sub = parser.add_subparsers(dest="command", required=True)
    run_p = sub.add_parser("run", help="레이더 한 번 실행")
    run_p.add_argument("--skip-google", action="store_true")
    run_p.add_argument("--skip-supply", action="store_true")
    run_p.add_argument("--date", help="기준 날짜 YYYY-MM-DD (폴더 이름에도 쓴다)")
    run_p.set_defaults(func=cmd_run)
    rec_p = sub.add_parser("record-result", help="편 영상 조회수 기록")
    rec_p.add_argument("--episode", required=True)
    rec_p.add_argument("--video", required=True)
    rec_p.set_defaults(func=cmd_record)
    args = parser.parse_args(argv)
    func: Callable[[argparse.Namespace], int] = args.func
    return func(args)


if __name__ == "__main__":
    raise SystemExit(main())
