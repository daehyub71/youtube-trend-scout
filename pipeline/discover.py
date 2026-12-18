"""채널 발굴 (T1-6 · T1-7) — 검색 화면 자료를 후보로 묶고, 추리고, API 로 확인해 저장한다.

실제 브라우저(ego)는 search_fn 으로 주입받는다. 테스트는 가짜 함수를 넣는다.
"""

from __future__ import annotations

import argparse
import json
import random
import time
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pipeline.api.quota import QuotaExceeded, load_budget, save_budget
from pipeline.api.youtube import YouTubeApiError, YouTubeClient
from pipeline.ego import search as ego_search
from pipeline.ego.search import EgoError
from pipeline.ego.textnum import strip_contacts
from pipeline.env import load_env
from pipeline.models import ChannelCard, ChannelStats, VideoHit
from pipeline.paths import cache_dir
from pipeline.safety import has_unsafe_word, is_korean_channel
from pipeline.store import Store

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SearchFn = Callable[[str, str, Path], tuple[list[VideoHit], list[ChannelCard]]]


@dataclass(frozen=True)
class Candidate:
    """검색 화면에서 모은 채널 후보 한 건."""

    channel_href: str
    name: str
    best_views: int  # 그 채널 영상 중 화면에서 본 최고 조회수, 없으면 0
    subscribers: int | None  # 채널 카드에서 본 값
    hits: int  # 이 채널이 나온 검색 쪽수(검색어 × 필터)
    queries: tuple[str, ...]


def _norm_href(href: str) -> str:
    """href 를 디코딩해 같은 채널이 둘로 갈리지 않게 한다."""
    return urllib.parse.unquote(href.strip())


def _pause_human() -> None:
    """사람 속도 쉼: 3~6초 무작위."""
    time.sleep(random.uniform(3, 6))


@dataclass
class _Acc:
    """채널 하나의 누적 상태(collect 내부용)."""

    name: str = ""
    best: int = 0
    subs: int | None = None
    hits: int = 0
    queries: list[str] = field(default_factory=list)


def _collect_stats(
    queries: list[str],
    filters: list[str],
    search_fn: SearchFn,
    raw_dir: Path,
    pause: Callable[[], None],
) -> tuple[list[Candidate], int, int]:
    """collect 본체. (후보, 검색 쪽수, 실패 쪽수)를 함께 돌려준다."""
    acc: dict[str, _Acc] = {}
    calls = 0
    failures = 0
    for i, query in enumerate(queries):
        for filter_name in filters:
            if calls > 0:
                pause()
            calls += 1
            try:
                videos, channels = search_fn(query, filter_name, raw_dir / f"{i:02d}_{filter_name}.json")
            except EgoError:
                failures += 1
                continue
            # 이 검색 쪽수에서 본 채널별 값(출현 수는 쪽수 기준으로 한 번만 센다)
            page: dict[str, _Acc] = {}
            for v in videos:
                href = _norm_href(v.channel_href)
                if not href:
                    continue
                entry = page.setdefault(href, _Acc())
                entry.name = entry.name or v.channel_name
                entry.best = max(entry.best, v.views or 0)
            for c in channels:
                href = _norm_href(c.channel_href)
                if not href:
                    continue
                entry = page.setdefault(href, _Acc())
                entry.name = entry.name or c.name
                if entry.subs is None:
                    entry.subs = c.subscribers
            for href, seen in page.items():
                state = acc.setdefault(href, _Acc())
                state.name = state.name or seen.name
                state.best = max(state.best, seen.best)
                if state.subs is None:
                    state.subs = seen.subs
                state.hits += 1
                if query not in state.queries:
                    state.queries.append(query)
    if calls > 0 and failures == calls:
        raise EgoError("모든 검색이 실패했다")
    cands = [
        Candidate(
            channel_href=href,
            name=s.name,
            best_views=s.best,
            subscribers=s.subs,
            hits=s.hits,
            queries=tuple(s.queries),
        )
        for href, s in acc.items()
    ]
    return cands, calls, failures


def collect(
    queries: list[str],
    filters: list[str],
    search_fn: SearchFn,
    raw_dir: Path,
    pause: Callable[[], None],
) -> list[Candidate]:
    """검색어 × 필터마다 검색하고 채널별로 묶는다.

    Args:
        queries: 검색어 목록.
        filters: FILTERS 의 키 목록.
        search_fn: (검색어, 필터, 원본 경로) → (영상, 채널) 함수. 기본은 ego 검색.
        raw_dir: 원본 JSON 을 둘 폴더.
        pause: 호출 사이에 부르는 쉼 함수.

    Returns:
        채널 후보 목록.

    Raises:
        EgoError: 모든 검색이 실패했을 때.
    """
    cands, _, _ = _collect_stats(queries, filters, search_fn, raw_dir, pause)
    return cands


def shortlist(
    cands: list[Candidate],
    limit: int = 100,
    min_subscribers: int = 1000,
    min_views: int = 3000,
) -> list[Candidate]:
    """문턱을 넘는 후보를 정렬해 앞 limit 개만 남긴다.

    구독자를 알면 구독자 문턱, 모르면 최고 조회수 문턱으로 본다.
    정렬: 출현 수 ↓ → 최고 조회수 ↓ → href.

    Args:
        cands: 후보 목록.
        limit: 최대 개수.
        min_subscribers: 구독자 문턱.
        min_views: 구독자를 모를 때 최고 조회수 문턱.

    Returns:
        추린 후보 목록.
    """
    passed = [
        c
        for c in cands
        if (c.subscribers is not None and c.subscribers >= min_subscribers)
        or (c.subscribers is None and c.best_views >= min_views)
    ]
    passed.sort(key=lambda c: (-c.hits, -c.best_views, c.channel_href))
    return passed[:limit]


def resolve(
    cands: list[Candidate], client: YouTubeClient
) -> list[tuple[Candidate, ChannelStats]]:
    """후보를 API 채널 통계와 짝짓는다. 찾지 못하거나 모르는 형식이면 건너뛴다.

    Args:
        cands: 추린 후보.
        client: YouTube API 클라이언트.

    Returns:
        (후보, 채널 통계) 쌍 목록.
    """
    pairs: list[tuple[Candidate, ChannelStats]] = []
    for cand in cands:
        href = cand.channel_href
        stats: ChannelStats | None = None
        try:
            if href.startswith("/@"):
                stats = client.fetch_channel_by_handle(href)
            elif href.startswith("/channel/"):
                cid = href[len("/channel/") :].split("/")[0].split("?")[0]
                if cid.startswith("UC"):
                    found = client.fetch_channels([cid])
                    stats = found[0] if found else None
        except YouTubeApiError:
            continue  # 이 채널만 건너뛴다. 쿼터 초과(QuotaExceeded)는 전파한다
        if stats is not None:
            pairs.append((cand, stats))
    return pairs


def admit(
    pairs: list[tuple[Candidate, ChannelStats]],
    store: Store,
    topic: str,
    now: str,
    unsafe_words: list[str],
) -> dict[str, int]:
    """한국 채널 · 거르는 낱말 · 차단을 거르고 통과한 채널을 저장한다.

    소개 글의 연락처는 저장 전에 지운다.

    Args:
        pairs: resolve 결과.
        store: 저장소.
        topic: 주제 이름.
        now: 현재 시각 ISO 8601.
        unsafe_words: 거르는 낱말 목록.

    Returns:
        {"new", "known", "not_korean", "unsafe", "blocked"} 개수.
    """
    counts = {"new": 0, "known": 0, "not_korean": 0, "unsafe": 0, "blocked": 0}
    for cand, stats in pairs:
        if store.is_blocked(stats.channel_id):
            counts["blocked"] += 1
            continue
        if not is_korean_channel(stats.title, stats.description, stats.country):
            counts["not_korean"] += 1
            continue
        if has_unsafe_word(f"{stats.title} {stats.description}", unsafe_words) is not None:
            counts["unsafe"] += 1
            continue
        handle = cand.channel_href if cand.channel_href.startswith("/@") else ""
        is_new = store.upsert_channel(
            stats.channel_id,
            stats.title,
            handle.removeprefix("/"),
            strip_contacts(stats.description),
            source="ego_search",
            now=now,
        )
        store.link_topic(stats.channel_id, topic, cand.queries[0] if cand.queries else "", now)
        store.clear_graduation(stats.channel_id, topic)  # 다시 발견되면 추적 졸업을 푼다 (F21)
        store.add_channel_snapshot(stats, now)
        counts["new" if is_new else "known"] += 1
    return counts


def admit_seeds(
    channel_ids: list[str], client: YouTubeClient, store: Store, topic: str, now: str
) -> int:
    """운영자가 준 시드 채널을 넣는다. 한국어 · 낱말 검사는 하지 않고 차단 목록만 본다.

    Args:
        channel_ids: 시드 채널 ID 목록.
        client: YouTube API 클라이언트.
        store: 저장소.
        topic: 주제 이름.
        now: 현재 시각 ISO 8601.

    Returns:
        새로 연결한 시드 채널 수.
    """
    if not channel_ids:
        return 0
    added = 0
    for stats in client.fetch_channels(channel_ids):
        if store.is_blocked(stats.channel_id):
            continue
        store.upsert_channel(
            stats.channel_id,
            stats.title,
            "",
            strip_contacts(stats.description),
            source="seed",
            now=now,
        )
        store.link_topic(stats.channel_id, topic, "seed", now)
        store.clear_graduation(stats.channel_id, topic)  # 다시 발견되면 추적 졸업을 푼다 (F21)
        store.add_channel_snapshot(stats, now)
        added += 1
    return added


def load_seeds(path: Path, topic: str) -> list[str]:
    """저장소 밖 seeds.json({"주제": ["UC…"]})에서 주제의 시드 채널 목록을 읽는다.

    Args:
        path: seeds.json 경로.
        topic: 주제 이름.

    Returns:
        시드 채널 ID 목록. 파일이나 주제가 없으면 빈 목록.
    """
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return [str(x) for x in data.get(topic, [])]


class CachedSearch:
    """같은 날 이미 읽은 검색 쪽은 저장소 밖 원문을 다시 쓰고, 없는 쪽만 브라우저로 읽는다(D52).

    원문의 검색어 · 필터가 지금 요청과 같을 때만 다시 쓴다. 사람 속도 쉬기는 실제로 읽을 때만.
    """

    def __init__(self, search_fn: SearchFn, pause: Callable[[], None]) -> None:
        self._search = search_fn
        self._pause = pause
        self.real_calls = 0
        self.reused = 0

    def __call__(
        self, query: str, filter_name: str, out_path: Path
    ) -> tuple[list[VideoHit], list[ChannelCard]]:
        """원문이 있으면 그것을, 없으면 실제 검색 결과를 돌려준다."""
        if out_path.exists():
            try:
                data = json.loads(out_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = None
            if isinstance(data, dict) and data.get("q") == query and data.get("fn") == filter_name:
                self.reused += 1
                return ego_search.parse_result(data)
        if self.real_calls > 0:
            self._pause()
        self.real_calls += 1
        return self._search(query, filter_name, out_path)


def _discover_once(
    store: Store,
    client: YouTubeClient,
    args: argparse.Namespace,
    cfg: dict[str, Any],
    unsafe: list[str],
    seeds: list[str],
    now: str,
    now_dt: datetime,
) -> int:
    """발굴 한 번(화면 검색 → 추림 → 확인 → 저장 → 시드)을 돌린다."""
    if not args.seeds_only:
        raw_dir = cache_dir() / "raw" / "search" / args.topic / now_dt.strftime("%Y%m%d")
        try:
            cached = CachedSearch(ego_search.search, _pause_human)
            cands, calls, failures = _collect_stats(
                cfg["queries"], cfg["filters"], cached, raw_dir, lambda: None
            )
        except EgoError as exc:
            print(f"중단: 검색 실패 — {exc}")
            return 1
        short = shortlist(cands, limit=args.limit)
        print(f"검색 쪽수 {calls}(새로 읽음 {cached.real_calls} · 원문 다시 씀 {cached.reused}) · 실패 {failures}")
        print(f"후보 {len(cands)} · 추림 {len(short)}")
        pairs = resolve(short, client)
        print(f"찾은 {len(pairs)}")
        counts = admit(pairs, store, args.topic, now, unsafe)
        print("admit " + " ".join(f"{k}={v}" for k, v in counts.items()))
    added = admit_seeds(seeds, client, store, args.topic, now)
    print(f"시드 {added}개 넣음 (설정 {len(seeds)}개)")
    return 0


def main(argv: list[str] | None = None) -> int:
    """발굴 한 번을 돌린다. python -m pipeline.discover --topic hiking [--limit 100] [--seeds-only]

    쿼터 사용량은 태평양 날짜 기준으로 저장소에 누적하며, 끝나면(오류 포함) 저장한다.

    Args:
        argv: 명령줄 인자. None 이면 sys.argv.

    Returns:
        종료 코드.
    """
    parser = argparse.ArgumentParser(description="채널 발굴")
    parser.add_argument("--topic", required=True)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--seeds-only", action="store_true", help="화면 검색을 건너뛰고 시드만 넣는다")
    args = parser.parse_args(argv)

    key = load_env(PROJECT_ROOT / ".env").get("YOUTUBE_API_KEY", "")
    if not key:
        print("중단: .env 에 YOUTUBE_API_KEY 가 없다")
        return 1
    topics = json.loads((PROJECT_ROOT / "config" / "topics.json").read_text(encoding="utf-8"))
    if args.topic not in topics:
        print(f"중단: 알 수 없는 주제 {args.topic}")
        return 1
    unsafe = [str(w) for w in json.loads((PROJECT_ROOT / "config" / "unsafe_words.json").read_text(encoding="utf-8"))]
    cfg = topics[args.topic]
    seeds = load_seeds(cache_dir() / "seeds.json", args.topic)
    now_dt = datetime.now(UTC)
    now = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    status = 1
    with Store() as store:
        budget = load_budget(store, now_dt)
        client = YouTubeClient(key, budget)
        try:
            status = _discover_once(store, client, args, cfg, unsafe, seeds, now, now_dt)
        except QuotaExceeded as exc:
            print(f"중단: {exc}")
        finally:
            save_budget(store, budget, now_dt)
    print(f"쓴 유닛 {budget.used} (오늘 누적)")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
