"""편 자료 묶음 만들기 (T3-2) · 편 전 팩트체크 (T3-6).

대상 채널을 지금 API 로 다시 받아 순위를 매기고, 상위 채널의 업로드 목록을 끝까지 읽어
EpisodeChannel 을 채운다. 공개 자료(episode.json)와 비공개 재료(context.json)를 나눠 쓴다.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pipeline.api.quota import QuotaExceeded, load_budget, save_budget
from pipeline.api.youtube import YouTubeApiError, YouTubeClient, long_playlist_id
from pipeline.ego.textnum import strip_contacts
from pipeline.env import load_env
from pipeline.metrics import close_calls, compute_metrics, rank, topic_long_count, year_start_utc
from pipeline.models import ChannelMetrics, ChannelStats, VideoStats
from pipeline.paths import cache_dir
from pipeline.publish_check import check_public, public_tags
from pipeline.review import eligible_channels, episode_status
from pipeline.schema import EPISODE_SCHEMA, Episode, EpisodeChannel, PublicTag, VideoRef
from pipeline.schema_io import episode_from_dict, episode_to_dict, validate_episode
from pipeline.snapshot import snapshot_channel
from pipeline.store import Store

PROJECT_ROOT = Path(__file__).resolve().parents[1]
UPLOAD_CAP = 2000  # 채널당 업로드 · 긴 영상 목록을 읽는 상한(넘으면 truncated)
CHANNEL_URL_PREFIX = "https://www.youtube.com/channel/"
CRITERIA_METRIC = "최근 공개 일반 영상 10편 총 조회수"
CRITERIA_EXCLUDE = "쇼츠 · 진행 중 라이브 제외, 지난 방송 포함"
CRITERIA_SOURCE = "YouTube Data API 수치로 자체 집계(YouTube 공식 순위 아님)"
CRITERIA_FALLBACK = "본인 표현 또는 운영자 확인"
INACTIVE_DAYS = 90
CHANGE_RATIO = 0.05


def _utc_text(moment: datetime) -> str:
    """UTC ISO 8601 (…Z) 문자열로 바꾼다."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _refresh_channel(
    store: Store, client: YouTubeClient, stats: ChannelStats, now: str
) -> ChannelMetrics:
    """채널 하나의 최신 지표를 받아 저장소에 넣고 지표를 돌려준다."""
    videos, metrics = snapshot_channel(stats.channel_id, stats, client, now)
    store.upsert_channel(
        stats.channel_id,
        stats.title,
        "",
        strip_contacts(stats.description),
        "api",
        now,
        avatar_url=stats.thumbnail_url,
    )
    store.add_channel_snapshot(stats, now)
    store.add_video_snapshots(videos, now)
    store.save_metrics(metrics)
    return metrics


def _full_list(
    client: YouTubeClient, channel_id: str
) -> tuple[list[VideoStats], list[str] | None, bool]:
    """채널의 업로드 목록을 상한까지 읽는다. 돌려주는 값: (영상들, 긴 영상 id 또는 None, 상한 도달 여부)."""
    ids = client.fetch_all_upload_ids(channel_id, UPLOAD_CAP + 1)  # 한 개 더 받아 상한 초과를 안다
    capped = len(ids) > UPLOAD_CAP
    ids = ids[:UPLOAD_CAP]
    long_ids = client.fetch_playlist_video_ids(long_playlist_id(channel_id), UPLOAD_CAP)
    videos = client.fetch_videos(ids) if ids else []
    return videos, (long_ids or None), capped


def _public_row(
    store: Store,
    rank_no: int,
    stats: ChannelStats,
    metrics: ChannelMetrics,
    videos: list[VideoStats],
    long_ids: list[str] | None,
    partners: list[str],
    reason: str,
) -> tuple[EpisodeChannel, dict[str, Any]]:
    """공개 한 줄과 비공개 재료 한 줄을 만든다."""
    info = store.channel_info(stats.channel_id) or {}
    full = compute_metrics(stats, videos, long_ids, metrics.asof)
    by_id = {v.video_id: v for v in videos}
    top = by_id.get(full.top_video_id)
    top_ref = VideoRef(top.video_id, top.title, top.views, top.published_at) if top else None
    first = min((v.published_at for v in videos), default="")
    title = str(info.get("title") or stats.title)
    row = EpisodeChannel(
        rank=rank_no,
        channel_id=stats.channel_id,
        title=title,
        handle=str(info.get("handle") or ""),
        url=CHANNEL_URL_PREFIX + stats.channel_id,
        subscribers=stats.subscribers,
        total_views=stats.view_count,
        video_count=stats.video_count,
        long_count=full.long_count,
        short_count=full.short_count,
        avg_views_recent=int(metrics.avg_views_recent or 0),
        total_views_recent=int(metrics.total_views_recent or 0),
        n_used=metrics.n_used,
        recent_video_ids=list(metrics.video_ids),
        efficiency=metrics.efficiency,
        upload_interval_days=metrics.upload_interval_days,
        top_video=top_ref,
        first_video_at=first,
        channel_created_at=stats.published_at,
        last_upload_at=metrics.last_upload_at,
        eligible_reason=reason,
        attributes=[
            PublicTag(str(t["attr"]), str(t["value"]), str(t["label"]), str(t["evidence"]))
            for t in public_tags(store, stats.channel_id)
        ],
        close_call_with=partners,
    )
    context: dict[str, Any] = {
        "channel_id": stats.channel_id,
        "rank": rank_no,
        "description": str(info.get("description") or ""),
        "recent_titles": [by_id[v].title if v in by_id else "" for v in metrics.video_ids],
        "top_video_title": top.title if top else "",
    }
    return row, context


def build_episode(
    store: Store,
    client: YouTubeClient,
    episode_key: str,
    episodes: dict[str, Any],
    topics: dict[str, Any],
    now: str,
    top_n: int = 10,
    reserve_n: int = 20,
) -> tuple[Episode, dict[str, Any]]:
    """편 자료 묶음과 비공개 context 를 만든다.

    Args:
        store: 저장소.
        client: YouTube API 클라이언트(쿼터 예산 포함).
        episode_key: 편 이름(config/episodes.json 키).
        episodes: 편 사전.
        topics: 주제 사전.
        now: 집계 시각 ISO 8601 UTC.
        top_n: 순위 채널 수(channels).
        reserve_n: 예비 채널 수(reserve).

    Returns:
        (편 자료, 비공개 context). context 는 LLM 재료이며 공개하지 않는다.

    Raises:
        ValueError: 채널이 하나도 없거나, 자료 검사 · 공개 검사에 걸릴 때.
    """
    cfg = episodes[episode_key]
    episode = dict(cfg, key=episode_key)
    targets = eligible_channels(store, episode_key, episodes, topics)

    failed: list[str] = []
    got = client.fetch_channels(targets) if targets else []
    found = {s.channel_id for s in got}
    failed += [cid for cid in targets if cid not in found]

    stats_by_id: dict[str, ChannelStats] = {}
    metrics_by_id: dict[str, ChannelMetrics] = {}
    for stats in got:
        try:
            metrics = _refresh_channel(store, client, stats, now)
        except YouTubeApiError:
            failed.append(stats.channel_id)
            continue
        if metrics.total_views_recent is None:
            continue
        stats_by_id[stats.channel_id] = stats
        metrics_by_id[stats.channel_id] = metrics

    # 새 지표로 적합도 · 최근성이 바뀌어 대상에서 빠진 채널은 편에 넣지 않는다.
    still = set(eligible_channels(store, episode_key, episodes, topics))
    turned = [cid for cid in metrics_by_id if cid not in still]
    for cid in turned:
        del metrics_by_id[cid]
        del stats_by_id[cid]
    if turned:
        print(f"새 지표로 대상에서 빠짐 {len(turned)}곳")

    ranked = rank(list(metrics_by_id.values()))
    if not ranked:
        raise ValueError("편 대상 채널의 최신 지표를 하나도 받지 못했다")

    wanted = top_n + reserve_n
    shown: list[ChannelMetrics] = []
    details: list[tuple[list[VideoStats], list[str] | None, bool]] = []
    truncated: list[str] = []
    min_long = cfg.get("min_topic_long_videos")
    since_utc = year_start_utc(now)
    topic_cfg = topics[str(cfg["topic"])] if min_long is not None else {}
    below_min = 0
    for metrics in ranked:
        if len(shown) >= wanted:
            break
        try:
            videos, long_ids, capped = _full_list(client, metrics.channel_id)
        except YouTubeApiError:
            failed.append(metrics.channel_id)
            continue
        if min_long is not None:
            # 올해 긴 주제 영상 수가 기준보다 적으면 편에서 뺀다(공개 자료에는 수를 싣지 않는다).
            count = topic_long_count(
                videos,
                long_ids,
                keywords=topic_cfg.get("keywords") or [],
                suffix_keywords=topic_cfg.get("suffix_keywords"),
                suffix_exclude=topic_cfg.get("suffix_exclude"),
                compete_keywords=topic_cfg.get("compete_keywords"),
                since_utc=since_utc,
            )
            if count < int(min_long):
                below_min += 1
                continue
        if capped:
            truncated.append(metrics.channel_id)
        shown.append(metrics)
        details.append((videos, long_ids, capped))

    partner_map: dict[str, list[str]] = {}
    for upper, lower in close_calls(shown):
        partner_map.setdefault(upper, []).append(lower)
        partner_map.setdefault(lower, []).append(upper)

    reason_of: dict[str, str] = {}
    rows: list[tuple[EpisodeChannel, dict[str, Any]]] = []
    for pos, (metrics, (videos, long_ids, _)) in enumerate(zip(shown, details, strict=True), start=1):
        cid = metrics.channel_id
        _, reason = episode_status(store, cid, episode)
        reason_of[cid] = reason
        rows.append(
            _public_row(
                store,
                pos,
                stats_by_id[cid],
                metrics,
                videos,
                long_ids,
                partner_map.get(cid, []),
                reason,
            )
        )

    public_rows = [r for r, _ in rows]
    ep = Episode(
        schema=EPISODE_SCHEMA,
        key=episode_key,
        title=str(cfg["title"]),
        asof=now,
        criteria={
            "metric": CRITERIA_METRIC,
            "exclude": CRITERIA_EXCLUDE,
            "conditions": str(cfg.get("conditions_text") or CRITERIA_FALLBACK),
            "source_note": CRITERIA_SOURCE,
        },
        channels=public_rows[:top_n],
        reserve=public_rows[top_n:],
    )
    problems = validate_episode(ep)
    if problems:
        raise ValueError("편 자료 검사 실패: " + "; ".join(problems))
    leaks = check_public(episode_to_dict(ep), store, episode_key, episodes, topics)
    if leaks:
        raise ValueError("공개 검사 실패: " + "; ".join(leaks))

    context: dict[str, Any] = {
        "episode": episode_key,
        "asof": now,
        "failed": failed,
        "truncated": truncated,
        "below_topic_min": below_min,
        "channels": [c for _, c in rows[:top_n]],
        "reserve": [c for _, c in rows[top_n:]],
    }
    return ep, context


def _label(channel: EpisodeChannel) -> str:
    return channel.title


def diff_episodes(old: Episode, new: Episode) -> list[str]:
    """이전 편 자료와 새 편 자료를 비교해 사람이 읽을 줄을 돌려준다(편 전 팩트체크).

    Args:
        old: 이전 편 자료.
        new: 새 편 자료.

    Returns:
        한국어 줄 목록. 바뀐 것이 없으면 빈 목록.
    """
    old_rows = {c.channel_id: c for c in old.channels + old.reserve}
    new_rows = {c.channel_id: c for c in new.channels + new.reserve}
    lines: list[str] = []

    for cid, nc in new_rows.items():
        oc = old_rows.get(cid)
        if oc is None:
            lines.append(f"새로 들어온 채널: {_label(nc)} (순위 {nc.rank})")
            continue
        if oc.rank != nc.rank:
            lines.append(f"순위 변동: {_label(nc)} {oc.rank}위 → {nc.rank}위")
        if oc.total_views_recent > 0:
            change = (nc.total_views_recent - oc.total_views_recent) / oc.total_views_recent
            if abs(change) > CHANGE_RATIO:
                lines.append(
                    f"총 조회수 {change * 100:+.1f}%: {_label(nc)} "
                    f"{oc.total_views_recent:,} → {nc.total_views_recent:,}"
                )
        if oc.subscribers != nc.subscribers:
            lines.append(
                f"구독자 변화: {_label(nc)} {_subs_text(oc.subscribers)} → {_subs_text(nc.subscribers)}"
            )

    for cid, oc in old_rows.items():
        if cid not in new_rows:
            lines.append(f"빠진 채널: {_label(oc)}")

    as_of = datetime.fromisoformat(new.asof)
    for nc in new.channels + new.reserve:
        if not nc.last_upload_at:
            continue
        idle = (as_of - datetime.fromisoformat(nc.last_upload_at)).days
        if idle > INACTIVE_DAYS:
            lines.append(
                f"활동 중단 의심: {_label(nc)} (마지막 일반 영상 {nc.last_upload_at[:10]}, {idle}일 전)"
            )
    return lines


def fill_total_episode(store: Store, ep: Episode) -> tuple[Episode, list[str]]:
    """편 자료의 줄마다 총 조회수 칸을 저장소 스냅샷 합계로 채운다(기존 자료 보정).

    각 영상은 편 asof 이하 가장 최근 스냅샷 조회수를 쓴다. 영상 하나라도 기록이 없으면
    그 채널은 ``avg_views_recent * n_used`` 로 채우고 경고한다. 합계와 평균 × 편수의 차이가
    편수보다 크면 경고한다. 총 조회수 순서가 바뀌면 순위 · 가까운 순위를 다시 매긴다.

    Args:
        store: 저장소.
        ep: 편 자료(옛 형식이어도 된다).

    Returns:
        (새 편 자료, 경고 문구 목록). 새 편 자료의 metric 은 새 기준 문구다.
    """
    warnings: list[str] = []

    def fill(ch: EpisodeChannel) -> EpisodeChannel:
        approx = ch.avg_views_recent * ch.n_used
        views: list[int] = []
        missing = 0
        for vid in ch.recent_video_ids:
            found = store.video_views_at(vid, ep.asof)
            if found is None:
                missing += 1
            else:
                views.append(found)
        if missing or not ch.recent_video_ids:
            warnings.append(f"기록 없는 영상 {missing}편: {_label(ch)} — 평균 × 편수로 채움")
            total = approx
        else:
            total = sum(views)
            if abs(total - approx) > ch.n_used:
                warnings.append(
                    f"합계와 평균 × 편수 차이가 큼: {_label(ch)} 합계 {total:,} · 평균×편수 {approx:,}"
                )
        return dataclasses.replace(ch, total_views_recent=int(total))

    everyone = sorted(
        [fill(c) for c in ep.channels + ep.reserve],
        key=lambda c: (-c.total_views_recent, c.channel_id),
    )
    if [c.channel_id for c in everyone] != [c.channel_id for c in ep.channels + ep.reserve]:
        warnings.append("총 조회수 순서가 바뀌어 순위를 다시 매겼다")
    close = _close_partners(everyone)
    rebuilt = [
        dataclasses.replace(c, rank=pos, close_call_with=close.get(c.channel_id, []))
        for pos, c in enumerate(everyone, start=1)
    ]
    split = len(ep.channels)
    new_ep = dataclasses.replace(
        ep,
        criteria={**ep.criteria, "metric": CRITERIA_METRIC},
        channels=rebuilt[:split],
        reserve=rebuilt[split:],
    )
    return new_ep, warnings


def _close_partners(rows: list[EpisodeChannel]) -> dict[str, list[str]]:
    """총 조회수 기준으로 이웃한 가까운 순위 채널 목록을 만든다."""
    metrics = [
        ChannelMetrics(
            channel_id=c.channel_id,
            asof="",
            avg_views_recent=c.avg_views_recent,
            n_used=c.n_used,
            total_views_recent=c.total_views_recent,
        )
        for c in rows
    ]
    partners: dict[str, list[str]] = {}
    for upper, lower in close_calls(metrics):
        partners.setdefault(upper, []).append(lower)
        partners.setdefault(lower, []).append(upper)
    return partners


def _fill_total_main(episode_key: str) -> int:
    """fill-total 명령 본체: 캐시의 episode.json 을 총 조회수 칸으로 채워 다시 쓴다."""
    path = cache_dir() / "episodes" / episode_key / "episode.json"
    if not path.exists():
        print(f"중단: 편 자료가 없다 {path}")
        return 1
    ep = episode_from_dict(json.loads(path.read_text(encoding="utf-8")))
    with Store() as store:
        new_ep, warnings = fill_total_episode(store, ep)
    problems = validate_episode(new_ep)
    if problems:
        print("중단: 편 자료 검사 실패: " + "; ".join(problems))
        return 1
    for line in warnings:
        print(f"경고: {line}")
    path.write_text(json.dumps(episode_to_dict(new_ep), ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"총 조회수 칸을 채워 저장: {path}")
    _print_table(new_ep)
    return 0


def _subs_text(value: int | None) -> str:
    return "비공개" if value is None else f"{value:,}"


def _load_config(name: str) -> dict[str, Any]:
    """config 폴더의 JSON 을 읽는다."""
    data: dict[str, Any] = json.loads((PROJECT_ROOT / "config" / name).read_text(encoding="utf-8"))
    return data


def _print_table(ep: Episode) -> None:
    """순위표를 출력한다. 가까운 순위(평균 차이 5% 이내)는 * 로 표시한다."""
    print("순위 제목 구독자 총조회수 일반/쇼츠 최고 인기 영상 조회수 첫 영상 날짜 가까운 순위")
    for c in ep.channels + ep.reserve:
        subs = _subs_text(c.subscribers)
        top_views = "-" if c.top_video is None else f"{c.top_video.views:,}"
        first = c.first_video_at[:10] or "-"
        close = "*" if c.close_call_with else " "
        print(
            f"{c.rank:>3} {c.title} {subs} {c.total_views_recent:,} "
            f"{c.long_count}/{c.short_count} {top_views} {first} {close}"
        )


def main(argv: list[str] | None = None) -> int:
    """편 자료 묶음 명령: build --episode <키>.

    Args:
        argv: 명령줄 인자. None 이면 sys.argv.

    Returns:
        종료 코드.
    """
    parser = argparse.ArgumentParser(description="편 자료 묶음 만들기")
    sub = parser.add_subparsers(dest="command", required=True)
    p_build = sub.add_parser("build", help="편 자료 묶음 만들기(API 호출)")
    p_build.add_argument("--episode", required=True)
    p_fill = sub.add_parser(
        "fill-total", help="이미 만든 편 자료에 총 조회수 칸을 저장소 스냅샷으로 채운다(API 호출 없음)"
    )
    p_fill.add_argument("--episode", required=True)
    args = parser.parse_args(argv)
    if args.command == "fill-total":
        return _fill_total_main(args.episode)

    episodes = _load_config("episodes.json")
    topics = _load_config("topics.json")
    if args.episode not in episodes:
        print(f"중단: 없는 편 {args.episode}")
        return 1
    key = load_env(PROJECT_ROOT / ".env").get("YOUTUBE_API_KEY", "")
    if not key:
        print("중단: .env 에 YOUTUBE_API_KEY 가 없다")
        return 1

    now_dt = datetime.now(UTC)
    now = _utc_text(now_dt)
    result: tuple[Episode, dict[str, Any], int] | None = None
    with Store() as store:
        budget = load_budget(store, now_dt)
        client = YouTubeClient(key, budget)
        try:
            ep, ctx = build_episode(store, client, args.episode, episodes, topics, now)
            result = (ep, ctx, budget.used)
        except (ValueError, YouTubeApiError, QuotaExceeded) as err:
            print(f"중단: {err}")
        finally:
            save_budget(store, budget, now_dt)
    if result is None:
        return 1
    ep, ctx, used = result

    out_dir = cache_dir() / "episodes" / args.episode
    out_dir.mkdir(parents=True, exist_ok=True)
    episode_path = out_dir / "episode.json"
    if episode_path.exists():
        prev = episode_from_dict(json.loads(episode_path.read_text(encoding="utf-8")))
        print("편 전 팩트체크(이전 대비)")
        changes = diff_episodes(prev, ep)
        for line in changes or ["바뀐 것 없음"]:
            print(f"  {line}")
        os.replace(episode_path, out_dir / "episode.prev.json")
    else:
        print("이전 자료 없음(첫 실행)")
    episode_path.write_text(
        json.dumps(episode_to_dict(ep), ensure_ascii=False, indent=1), encoding="utf-8"
    )
    (out_dir / "context.json").write_text(
        json.dumps(ctx, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    _print_table(ep)
    below = int(ctx.get("below_topic_min", 0))
    if below:
        print(f"조건 미달 {below}개")
    print(f"쓴 유닛 {used} · 저장 {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
