"""출연 확인 목록 (D26) — 편 대상 여부를 정하고 운영자가 로컬에서 확인하는 자료를 만든다.

판정 우선순위: 운영자 결정 > 휴면(inactive) > 본인 표현(self_tag) > 근거 없음(no_evidence).
이 모듈은 공개 자료를 쓰지 않는다. 확인 화면 · 공개 검사(publish_check)가 이 결과를 쓴다.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pipeline.attributes import find_self_tags, load_rules
from pipeline.snapshot import ranking_kwargs, ranking_table
from pipeline.store import Store

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RECENT_TITLES_SHOWN = 5
CHANNEL_URL_PREFIX = "https://www.youtube.com/channel/"


def _parse_utc(text: str) -> datetime | None:
    """ISO 8601 (…Z) 를 시간대 있는 datetime 으로 바꾼다. 못 읽으면 None."""
    if not text:
        return None
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    return moment


def episode_status(store: Store, channel_id: str, episode: dict[str, Any]) -> tuple[str, str]:
    """채널의 편 대상 상태와 이유를 돌려준다.

    Args:
        store: 저장소.
        channel_id: 채널 ID.
        episode: 편 항목(conditions · active_days, 그리고 운영자 결정 조회용 "key").
            review_queue 는 "key" 를 채워서 넘긴다.

    Returns:
        (상태, 이유). 상태는 "target" · "skip" · "unconfirmed", 이유는
        "operator" · "inactive" · "self_tag" · "no_evidence" · "auto".
    """
    decided = store.get_eligibility(channel_id, str(episode.get("key", "")))
    if decided is not None:
        return str(decided["status"]), "operator"

    metrics = store.latest_metrics(channel_id)
    if metrics is not None:
        asof = _parse_utc(metrics.asof)
        last = _parse_utc(metrics.last_upload_at)
        active_days = int(episode.get("active_days", 0))
        if (
            asof is not None
            and last is not None
            and active_days > 0
            and (asof - last).days > active_days
        ):
            return "skip", "inactive"

    conditions: dict[str, str] = episode.get("conditions") or {}
    if not conditions:
        # 조건이 없는 편(주제 규칙만 적용)은 자동 대상이다. 사람 속성 확인은 하지 않는다.
        return "target", "auto"
    auto = store.self_tags(channel_id)
    matched = all(
        any(t["attr"] == attr and t["value"] == value for t in auto)
        for attr, value in conditions.items()
    )
    if matched:
        return "target", "self_tag"
    return "unconfirmed", "no_evidence"


def review_queue(
    store: Store,
    episode_key: str,
    episodes: dict[str, Any],
    topics: dict[str, Any],
) -> list[dict[str, Any]]:
    """편 주제의 채널을 확인 목록 줄로 만든다. 제외 줄도 빼지 않는다.

    정렬: 순위 있는 줄(rank 오름차순) → 제외 줄(총 조회수 내림차순).

    Args:
        store: 저장소.
        episode_key: 편 이름.
        episodes: 편 사전(episode_key → 편 항목).
        topics: 주제 사전(config/topics.json).

    Returns:
        rank · channel_id · title · subscribers · avg_views_recent · total_views_recent · fit · dropped ·
        last_upload_at · status · reason · tags · recent_titles · channel_url 줄 목록.
    """
    episode = dict(episodes[episode_key], key=episode_key)
    topic_cfg = topics[str(episode["topic"])]
    table = ranking_table(str(episode["topic"]), store, **ranking_kwargs(topic_cfg))
    rows: list[dict[str, Any]] = []
    for r in table:
        cid = str(r["channel_id"])
        status, reason = episode_status(store, cid, episode)
        rows.append(
            {
                "rank": r["rank"],
                "channel_id": cid,
                "title": r["title"],
                "subscribers": r["subscribers"],
                "avg_views_recent": r["avg_views_recent"],
                "total_views_recent": r["total_views_recent"],
                "fit": r["fit"],
                "dropped": r["dropped"],
                "last_upload_at": r["last_upload_at"],
                "status": status,
                "reason": reason,
                "tags": store.self_tags(cid, include_rejected=True),
                "recent_titles": store.recent_video_titles(cid)[:RECENT_TITLES_SHOWN],
                "channel_url": CHANNEL_URL_PREFIX + cid,
            }
        )
    ranked = sorted((r for r in rows if r["rank"] is not None), key=lambda r: int(r["rank"]))
    dropped = sorted(
        (r for r in rows if r["rank"] is None),
        key=lambda r: -(r["total_views_recent"] or 0),
    )
    return ranked + dropped


def refresh_tags(
    store: Store,
    topic: str,
    rules: dict[str, Any],
    now: str,
) -> dict[str, int]:
    """주제 채널 전부의 본인 표현 태그를 다시 찾아 저장한다.

    Args:
        store: 저장소.
        topic: 주제 이름.
        rules: load_rules 결과.
        now: 찾은 시각 ISO 8601.

    Returns:
        {"channels": 처리한 채널 수, "tagged": 태그가 하나 이상 나온 채널 수,
        "tags": 새로 찾은 태그 총수}.
    """
    summary = {"channels": 0, "tagged": 0, "tags": 0}
    for cid in store.channels_for_topic(topic, include_graduated=True):
        info = store.channel_info(cid)
        if info is None:
            continue
        tags = find_self_tags(
            str(info["title"]),
            str(info["description"]),
            store.recent_video_titles(cid),
            rules,
        )
        store.replace_self_tags(cid, tags, now)
        summary["channels"] += 1
        if tags:
            summary["tagged"] += 1
        summary["tags"] += len(tags)
    return summary


def eligible_channels(
    store: Store,
    episode_key: str,
    episodes: dict[str, Any],
    topics: dict[str, Any],
) -> list[str]:
    """편에 나갈 수 있는 채널 ID 목록(rank 순).

    target 이고, 제외(dropped)가 아니거나 운영자가 target 으로 정한 채널만 넣는다.

    Args:
        store: 저장소.
        episode_key: 편 이름.
        episodes: 편 사전.
        topics: 주제 사전.

    Returns:
        채널 ID 목록.
    """
    queue = review_queue(store, episode_key, episodes, topics)
    return [
        str(r["channel_id"])
        for r in queue
        if r["status"] == "target" and (r["dropped"] is None or r["reason"] == "operator")
    ]


def _load_config(name: str) -> dict[str, Any]:
    """config 폴더의 JSON 을 읽는다."""
    data: dict[str, Any] = json.loads((PROJECT_ROOT / "config" / name).read_text(encoding="utf-8"))
    return data


def main(argv: list[str] | None = None) -> int:
    """출연 확인 명령: refresh(태그 다시 찾기) · list(편의 확인 표).

    Args:
        argv: 명령줄 인자. None 이면 sys.argv.

    Returns:
        종료 코드.
    """
    parser = argparse.ArgumentParser(description="출연 확인 목록")
    sub = parser.add_subparsers(dest="command", required=True)
    p_refresh = sub.add_parser("refresh", help="본인 표현 태그 다시 찾기")
    p_refresh.add_argument("--topic", required=True)
    p_list = sub.add_parser("list", help="편의 확인 표 보기")
    p_list.add_argument("--episode", required=True)
    p_excl = sub.add_parser("exclude-topic", help="이 주제 아님 표시")
    p_excl.add_argument("--topic", required=True)
    p_excl.add_argument("--channel", required=True)
    p_excl.add_argument("--reason", required=True)
    p_incl = sub.add_parser("include-topic", help="이 주제 아님 표시 해제")
    p_incl.add_argument("--topic", required=True)
    p_incl.add_argument("--channel", required=True)
    args = parser.parse_args(argv)

    if args.command in ("exclude-topic", "include-topic"):
        now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        with Store() as store:
            if args.command == "exclude-topic":
                store.exclude_from_topic(args.channel, args.topic, args.reason, now)
                print(f"{args.channel} 주제 제외 표시 ({args.topic})")
            else:
                store.include_in_topic(args.channel, args.topic)
                print(f"{args.channel} 주제 제외 표시 해제 ({args.topic})")
        return 0

    if args.command == "refresh":
        rules = load_rules(PROJECT_ROOT / "config" / "attributes.json")
        now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        with Store() as store:
            s = refresh_tags(store, args.topic, rules, now)
        print(f"채널 {s['channels']} · 태그 있음 {s['tagged']} · 태그 {s['tags']}")
        return 0

    episodes = _load_config("episodes.json")
    topics = _load_config("topics.json")
    if args.episode not in episodes:
        print(f"중단: 없는 편 {args.episode}")
        return 1
    with Store() as store:
        queue = review_queue(store, args.episode, episodes, topics)
    print("순위 상태 이유 태그 제목")
    counts: dict[str, int] = {}
    for r in queue:
        counts[str(r["status"])] = counts.get(str(r["status"]), 0) + 1
        rank_text = "-" if r["rank"] is None else str(r["rank"])
        tags = ",".join(f"{t['attr']}:{t['value']}({t['status']})" for t in r["tags"]) or "-"
        print(f"{rank_text:>3} {r['status']:<11} {r['reason']:<12} {tags} {r['title']}")
    print("개수 " + " · ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
