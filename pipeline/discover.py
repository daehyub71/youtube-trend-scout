"""채널 발굴 (T1-6 · T1-7 · D67) — YouTube Data API search.list 로 후보를 모으고, 추리고, API 로 확인해 저장한다.

검색은 API 만 쓴다. 유튜브 검색 화면을 브라우저로 읽지 않는다(D67).
쿼터 예약(reserve)을 지키며, --auto 는 7일 넘게 안 돈 주제를 오래된 순으로 돈다.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pipeline.api.quota import COST_SEARCH, QuotaBudget, QuotaExceeded, load_budget, save_budget
from pipeline.api.youtube import YouTubeApiError, YouTubeClient
from pipeline.ego.textnum import strip_contacts
from pipeline.env import load_env
from pipeline.models import ChannelStats
from pipeline.paths import cache_dir
from pipeline.safety import has_unsafe_word, is_korean_channel
from pipeline.store import Store

PROJECT_ROOT = Path(__file__).resolve().parents[1]
# 구독자 문턱(resolve 뒤). 숨긴 구독자(None)는 문턱 아래로 본다.
MIN_SUBSCRIBERS = 1000
# --auto 가 다시 돌리는 간격
AUTO_INTERVAL = timedelta(days=7)
# 주제별 마지막 완료 시각 메타 키 접두어
META_LAST_PREFIX = "discover_last:"
# 기본 쿼터 예약(유닛). 발굴이 이 여유를 남기고 멈춘다.
DEFAULT_RESERVE = 2500

# (검색어, 필터) → [(채널 id, 채널 이름)]. 이름은 모르면 "".
SearchFn = Callable[[str, str], list[tuple[str, str]]]


class DiscoverError(RuntimeError):
    """발굴 한 번이 끝까지 돌지 못한 경우(모든 검색 실패 등)."""


@dataclass(frozen=True)
class Candidate:
    """검색으로 모은 채널 후보 한 건. channel_href 는 /channel/<UC id> 형식이다."""

    channel_href: str
    name: str
    best_views: int  # 조회수는 search.list 에 없으므로 0
    subscribers: int | None  # 검색 단계에서는 모른다(None)
    hits: int  # 이 채널이 나온 검색 호출 수(검색어 × 필터)
    queries: tuple[str, ...]


@dataclass
class _Acc:
    """채널 하나의 누적 상태(collect 내부용)."""

    name: str = ""
    hits: int = 0
    queries: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class CollectResult:
    """collect 결과.

    Attributes:
        candidates: 채널 후보 목록.
        calls: 실제로 부른 검색 수.
        failures: 실패한 검색 수.
        complete: 쿼터 예약 때문에 멈추지 않고 끝까지 돌았으면 True.
    """

    candidates: list[Candidate]
    calls: int
    failures: int
    complete: bool


def api_search_fn(client: YouTubeClient, now: datetime) -> SearchFn:
    """필터 이름을 search.list 호출로 바꾼 검색 함수를 만든다.

    none: video · relevance · KR · ko · 50개 / week: 같은데 지금 − 7일 이후 /
    channel: channel 검색 50개.

    Args:
        client: YouTube API 클라이언트(쿼터 예산을 공유한다).
        now: 기준 시각(week 필터의 publishedAfter 계산용, UTC).

    Returns:
        (검색어, 필터) → (채널 id, 채널 이름) 목록을 돌려주는 함수.
    """
    after_week = (now - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def search(query: str, filter_name: str) -> list[tuple[str, str]]:
        if filter_name == "none":
            return client.search_video_channels(query, None)
        if filter_name == "week":
            return client.search_video_channels(query, after_week)
        if filter_name == "channel":
            return [(cid, "") for cid in client.search_channels(query, max_results=50)]
        raise DiscoverError(f"알 수 없는 필터 {filter_name}")

    return search


def collect(
    queries: list[str],
    filters: list[str],
    search_fn: SearchFn,
    budget: QuotaBudget,
    reserve: int,
) -> CollectResult:
    """검색어 × 필터마다 검색하고 채널 id 별로 묶는다. 예약을 지킬 수 없으면 멈춘다.

    각 검색 전에 남은 쿼터가 100 + reserve 보다 적은지 본다. 적으면 그 주제는 미완료로 두고 멈춘다.

    Args:
        queries: 검색어 목록.
        filters: 필터 이름 목록(none · week · channel).
        search_fn: 검색 함수.
        budget: 쿼터 예산(검색 한 번마다 search_fn 이 쓴다고 본다).
        reserve: 남겨 둘 쿼터 유닛.

    Returns:
        CollectResult.

    Raises:
        DiscoverError: 실제로 부른 모든 검색이 실패했을 때.
    """
    acc: dict[str, _Acc] = {}
    calls = 0
    failures = 0
    complete = True
    for query in queries:
        for filter_name in filters:
            if budget.remaining < COST_SEARCH + reserve:
                complete = False
                break
            calls += 1
            try:
                found = search_fn(query, filter_name)
            except YouTubeApiError:
                failures += 1
                continue
            page: dict[str, _Acc] = {}
            for cid, title in found:
                if not cid:
                    continue
                entry = page.setdefault(f"/channel/{cid}", _Acc())
                entry.name = entry.name or title
            for href, seen in page.items():
                state = acc.setdefault(href, _Acc())
                state.name = state.name or seen.name
                state.hits += 1
                if query not in state.queries:
                    state.queries.append(query)
        if not complete:
            break
    if calls > 0 and failures == calls:
        raise DiscoverError("모든 검색이 실패했다")
    cands = [
        Candidate(
            channel_href=href,
            name=s.name,
            best_views=0,
            subscribers=None,
            hits=s.hits,
            queries=tuple(s.queries),
        )
        for href, s in acc.items()
    ]
    return CollectResult(candidates=cands, calls=calls, failures=failures, complete=complete)


def shortlist(
    cands: list[Candidate],
    limit: int = 100,
    min_subscribers: int = 1000,
    min_views: int = 3000,
) -> list[Candidate]:
    """문턱을 넘는 후보를 정렬해 앞 limit 개만 남긴다.

    구독자를 알면 구독자 문턱, 조회수만 알면 조회수 문턱으로 본다. 둘 다 모르면(API 검색 후보)
    버리지 않는다 — resolve 뒤 구독자 문턱(apply_subscriber_floor)으로 거른다.
    정렬: 출현 수 ↓ → 최고 조회수 ↓ → href.

    Args:
        cands: 후보 목록.
        limit: 최대 개수.
        min_subscribers: 구독자 문턱.
        min_views: 조회수만 알 때의 최고 조회수 문턱.

    Returns:
        추린 후보 목록.
    """
    passed: list[Candidate] = []
    for c in cands:
        if c.subscribers is not None:
            ok = c.subscribers >= min_subscribers
        elif c.best_views > 0:
            ok = c.best_views >= min_views
        else:
            ok = True
        if ok:
            passed.append(c)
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


def apply_subscriber_floor(
    pairs: list[tuple[Candidate, ChannelStats]], min_subscribers: int = MIN_SUBSCRIBERS
) -> list[tuple[Candidate, ChannelStats]]:
    """resolve 뒤 구독자 문턱을 적용한다. 숨긴 구독자(None)는 뺀다.

    Args:
        pairs: resolve 결과.
        min_subscribers: 구독자 문턱(이상이면 통과).

    Returns:
        문턱을 넘은 쌍 목록.
    """
    return [(c, s) for c, s in pairs if s.subscribers is not None and s.subscribers >= min_subscribers]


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
            source="api_search",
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


def discover_topic(
    store: Store,
    client: YouTubeClient,
    budget: QuotaBudget,
    search_fn: SearchFn,
    topic: str,
    cfg: dict[str, Any],
    unsafe: list[str],
    seeds: list[str],
    now: str,
    limit: int,
    reserve: int,
    seeds_only: bool,
) -> bool:
    """주제 하나를 발굴한다(검색 → 추림 → 구독자 문턱 → 확인 → 저장 → 시드).

    끝까지 돌았을 때만 discover_last:<주제> 메타를 남긴다. 예산 때문에 멈추면 남기지 않는다.

    Args:
        store: 저장소.
        client: YouTube API 클라이언트.
        budget: 쿼터 예산.
        search_fn: 검색 함수.
        topic: 주제 이름.
        cfg: config/topics.json 의 주제 설정(queries · filters).
        unsafe: 거르는 낱말 목록.
        seeds: 시드 채널 ID 목록.
        now: 현재 시각 ISO 8601.
        limit: 추림 상한.
        reserve: 남겨 둘 쿼터 유닛.
        seeds_only: True 면 검색을 건너뛰고 시드만 넣는다.

    Returns:
        이 주제를 끝까지 돌았으면 True.

    Raises:
        DiscoverError: 모든 검색이 실패했을 때.
    """
    complete = True
    if not seeds_only:
        result = collect(cfg["queries"], cfg["filters"], search_fn, budget, reserve)
        complete = result.complete
        short = shortlist(result.candidates, limit=limit)
        print(f"검색 {result.calls}쪽 · 실패 {result.failures} · 쿼터 남음 {budget.remaining}")
        print(f"후보 {len(result.candidates)} · 추림 {len(short)}")
        pairs = apply_subscriber_floor(resolve(short, client))
        print(f"구독자 {MIN_SUBSCRIBERS} 명 이상 · 찾은 {len(pairs)}")
        counts = admit(pairs, store, topic, now, unsafe)
        print("admit " + " ".join(f"{k}={v}" for k, v in counts.items()))
        if not complete:
            print(f"미완료: 쿼터 예약 {reserve} 를 지키려고 검색을 멈췄다 — 다음 자동 실행에서 이어 간다")
    added = admit_seeds(seeds, client, store, topic, now)
    print(f"시드 {added}개 넣음 (설정 {len(seeds)}개)")
    if complete and not seeds_only:
        store.set_meta(f"{META_LAST_PREFIX}{topic}", now)
    return complete


def stale_topics(topics: list[str], store: Store, now: datetime) -> list[str]:
    """7일 넘게 안 돈 주제와 한 번도 안 돈 주제를 오래된 순(없음이 가장 먼저)으로 돌려준다.

    Args:
        topics: 주제 키 목록.
        store: 저장소(discover_last 메타를 읽는다).
        now: 현재 시각(시각대 있음).

    Returns:
        돌릴 주제 키 목록.
    """
    floor = datetime.min.replace(tzinfo=UTC)
    due: list[tuple[datetime, str]] = []
    for topic in topics:
        raw = store.get_meta(f"{META_LAST_PREFIX}{topic}")
        last = datetime.fromisoformat(raw) if raw else None
        if last is None:
            due.append((floor, topic))
        elif now - last > AUTO_INTERVAL:
            due.append((last, topic))
    due.sort(key=lambda x: (x[0], x[1]))
    return [topic for _, topic in due]


def run_auto(
    store: Store,
    client: YouTubeClient,
    budget: QuotaBudget,
    search_fn: SearchFn,
    topics: dict[str, Any],
    seeds_map: dict[str, list[str]],
    unsafe: list[str],
    now: str,
    now_dt: datetime,
    limit: int,
    reserve: int,
) -> int:
    """7일 넘은 주제를 오래된 순으로 하나씩 돌린다. 예산 여유가 없어지면 멈춘다.

    Args:
        store: 저장소.
        client: YouTube API 클라이언트.
        budget: 쿼터 예산.
        search_fn: 검색 함수.
        topics: config/topics.json 전체.
        seeds_map: 주제 → 시드 채널 ID 목록.
        unsafe: 거르는 낱말 목록.
        now: 현재 시각 ISO 8601.
        now_dt: 현재 시각(시각대 있음).
        limit: 추림 상한.
        reserve: 남겨 둘 쿼터 유닛.

    Returns:
        실패한 주제가 없으면 0, 있으면 1.
    """
    failed = 0
    for topic in stale_topics(list(topics), store, now_dt):
        if budget.remaining < COST_SEARCH + reserve:
            print(f"쿼터 여유 부족(남음 {budget.remaining}) — 자동 발굴을 여기서 멈춘다")
            break
        print(f"--- 주제 {topic} ---")
        try:
            complete = discover_topic(
                store, client, budget, search_fn, topic, topics[topic], unsafe,
                seeds_map.get(topic, []), now, limit, reserve, False,
            )
        except DiscoverError as exc:
            print(f"주제 {topic} 중단: {exc}")
            failed += 1
            continue
        if not complete:
            print(f"주제 {topic} 미완료 — 자동 발굴을 멈춘다")
            break
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    """발굴을 돌린다. python -m pipeline.discover --topic hiking | --auto [--limit 100] [--reserve 2500]

    쿼터 사용량은 태평양 날짜 기준으로 저장소에 누적하며, 끝나면(오류 포함) 저장한다.

    Args:
        argv: 명령줄 인자. None 이면 sys.argv.

    Returns:
        종료 코드. 예산 때문에 멈춘 것은 오류가 아니다(0).
    """
    parser = argparse.ArgumentParser(description="채널 발굴 (YouTube Data API search.list)")
    parser.add_argument("--topic", default=None)
    parser.add_argument("--auto", action="store_true", help="7일 넘게 안 돈 주제를 오래된 순으로 돈다")
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--reserve", type=int, default=DEFAULT_RESERVE, help="남겨 둘 쿼터 유닛")
    parser.add_argument("--seeds-only", action="store_true", help="검색을 건너뛰고 시드만 넣는다")
    args = parser.parse_args(argv)
    if not args.auto and not args.topic:
        print("중단: --topic 또는 --auto 가 필요하다")
        return 1

    key = load_env(PROJECT_ROOT / ".env").get("YOUTUBE_API_KEY", "")
    if not key:
        print("중단: .env 에 YOUTUBE_API_KEY 가 없다")
        return 1
    topics = json.loads((PROJECT_ROOT / "config" / "topics.json").read_text(encoding="utf-8"))
    if args.topic and args.topic not in topics:
        print(f"중단: 알 수 없는 주제 {args.topic}")
        return 1
    unsafe = [str(w) for w in json.loads((PROJECT_ROOT / "config" / "unsafe_words.json").read_text(encoding="utf-8"))]
    seeds_path = cache_dir() / "seeds.json"
    now_dt = datetime.now(UTC)
    now = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    status = 1
    with Store() as store:
        budget = load_budget(store, now_dt)
        client = YouTubeClient(key, budget)
        search_fn = api_search_fn(client, now_dt)
        try:
            if args.auto:
                seeds_map = {t: load_seeds(seeds_path, t) for t in topics}
                status = run_auto(
                    store, client, budget, search_fn, topics, seeds_map, unsafe,
                    now, now_dt, args.limit, args.reserve,
                )
            else:
                seeds = load_seeds(seeds_path, args.topic)
                try:
                    complete = discover_topic(
                        store, client, budget, search_fn, args.topic, topics[args.topic], unsafe,
                        seeds, now, args.limit, args.reserve, args.seeds_only,
                    )
                except DiscoverError as exc:
                    print(f"중단: 검색 실패 — {exc}")
                    complete = None
                if complete is not None:
                    status = 0
                    if not complete:
                        print(f"주제 {args.topic} 미완료 (쿼터 예약 때문에 멈춤) — 완료로 기록하지 않았다")
        except QuotaExceeded as exc:
            print(f"중단: {exc}")
        finally:
            save_budget(store, budget, now_dt)
    print(f"쓴 유닛 {budget.used} (오늘 누적)")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
