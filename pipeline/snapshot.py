"""일일 스냅샷 (T1-8) — 주제 채널의 API 통계를 받아 지표를 계산하고 저장한다.

긴 영상 재생목록(UULF…)이 있으면 15개만 받아 쇼츠를 가리고, 없으면 업로드 목록 50개를
180초 기준으로 가린다. 유닛은 호출 전에 예산에서 빼므로 쿼터 초과 시 그 호출은 나가지 않는다.
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pipeline.api.quota import QuotaExceeded, load_budget, save_budget
from pipeline.api.youtube import (
    YouTubeApiError,
    YouTubeClient,
    long_playlist_id,
    uploads_playlist_id,
)
from pipeline.ego.textnum import strip_contacts
from pipeline.env import load_env
from pipeline.metrics import close_calls, compute_metrics, rank, topic_fit
from pipeline.models import ChannelMetrics, ChannelStats, VideoStats
from pipeline.paths import cache_dir
from pipeline.store import Store
from pipeline.tracking import (
    TrackInfo,
    TrackingConfig,
    load_config,
    load_protected,
    select_graduations,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
LONG_PLAYLIST_ITEMS = 15
UPLOADS_ITEMS = 50
CHANNEL_CHUNK = 50
PURGE_DAYS = 30
RANK_ROWS_SHOWN = 40
DROPPED_ROWS_SHOWN = 30
DROP_REASONS = ("operator_excluded", "low_fit", "other_topic")


def snapshot_channel(
    channel_id: str, stats: ChannelStats, client: YouTubeClient, asof: str
) -> tuple[list[VideoStats], ChannelMetrics]:
    """채널 하나의 영상 통계와 지표를 받는다.

    Args:
        channel_id: 채널 ID ("UC…").
        stats: 채널 통계(구독자 포함).
        client: YouTube API 클라이언트.
        asof: 집계 시각 ISO 8601.

    Returns:
        (받은 영상 목록, 채널 지표).
    """
    long_ids = client.fetch_playlist_video_ids(long_playlist_id(channel_id), LONG_PLAYLIST_ITEMS)
    if long_ids:
        videos = client.fetch_videos(long_ids)
        return videos, compute_metrics(stats, videos, long_ids, asof)
    uploads = client.fetch_playlist_video_ids(uploads_playlist_id(channel_id), UPLOADS_ITEMS)
    videos = client.fetch_videos(uploads)
    return videos, compute_metrics(stats, videos, None, asof)


def _iso(moment: datetime) -> str:
    """UTC ISO 8601 (…Z) 문자열로 바꾼다."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def purge_old_files(root: Path, cutoff_epoch: float) -> int:
    """root 아래에서 수정 시각이 cutoff_epoch 보다 이전인 파일을 지운다.

    Args:
        root: 정리할 폴더. 없으면 0.
        cutoff_epoch: 기준 시각(유닉스 초).

    Returns:
        지운 파일 수.
    """
    if not root.is_dir():
        return 0
    removed = 0
    for path in list(root.rglob("*")):
        if path.is_file() and path.stat().st_mtime < cutoff_epoch:
            os.remove(path)
            removed += 1
    return removed


def run(
    topic: str,
    store: Store,
    client: YouTubeClient,
    now: str,
    file_roots: list[Path] | None = None,
) -> dict[str, int]:
    """주제의 채널 전부를 스냅샷한다.

    묶음(50개)이나 채널 하나가 실패하면 세고 계속한다. 쿼터가 넘치면 멈춘다.
    끝의 30일 삭제(저장소 표 · file_roots 의 파일)는 어떤 경우에도 실행한다.

    Args:
        topic: 주제 이름.
        store: 저장소.
        client: YouTube API 클라이언트.
        now: 현재 시각 ISO 8601.
        file_roots: 수정 시각 30일 지난 파일을 지울 폴더들. None 이면 파일은 건드리지 않는다.

    Returns:
        {"channels", "failed", "purged", "files", "units"} 값.
    """
    summary = {"channels": 0, "failed": 0, "purged": 0, "files": 0, "units": 0}
    ids = store.channels_for_topic(topic)
    try:
        for start in range(0, len(ids), CHANNEL_CHUNK):
            chunk = ids[start : start + CHANNEL_CHUNK]
            try:
                got = client.fetch_channels(chunk)
            except YouTubeApiError:
                summary["failed"] += len(chunk)
                continue
            found = {s.channel_id for s in got}
            summary["failed"] += sum(1 for cid in chunk if cid not in found)
            for stats in got:
                try:
                    videos, metrics = snapshot_channel(stats.channel_id, stats, client, now)
                except YouTubeApiError:
                    summary["failed"] += 1
                    continue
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
                summary["channels"] += 1
    except QuotaExceeded:
        pass  # 쿼터 초과: 여기서 멈추고 이미 저장한 채널은 남긴다
    finally:
        cutoff_dt = datetime.fromisoformat(now) - timedelta(days=PURGE_DAYS)
        summary["purged"] = sum(store.purge_older_than(_iso(cutoff_dt)).values())
        if file_roots:
            summary["files"] = sum(purge_old_files(root, cutoff_dt.timestamp()) for root in file_roots)
        summary["units"] = client.budget.used
    return summary


def ranking_kwargs(cfg: dict[str, Any]) -> dict[str, Any]:
    """주제 설정(topics.json 항목)을 ranking_table 인자로 바꾼다.

    Args:
        cfg: 주제 설정 사전.

    Returns:
        keywords · min_fit · suffix_keywords · suffix_exclude · compete_keywords 사전.
    """
    return {
        "keywords": cfg.get("keywords"),
        "min_fit": float(cfg.get("min_fit", 0.0)),
        "suffix_keywords": cfg.get("suffix_keywords"),
        "suffix_exclude": cfg.get("suffix_exclude"),
        "compete_keywords": cfg.get("compete_keywords"),
    }


def ranking_table(
    topic: str,
    store: Store,
    keywords: list[str] | None = None,
    min_fit: float = 0.0,
    suffix_keywords: list[str] | None = None,
    suffix_exclude: list[str] | None = None,
    compete_keywords: list[str] | None = None,
) -> list[dict[str, Any]]:
    """주제 채널의 최근 지표를 순위표로 만든다.

    제외 규칙(확인 순서): 가장 최근 날짜(앞 10자)와 다른 날짜의 지표는 "stale",
    운영자가 주제 제외로 표시한 채널은 "operator_excluded", 적합도(fit)가 min_fit 미만이면
    "low_fit", 경쟁 주제 적합도(compete fit)가 주제 적합도 이상이고 0보다 크면 "other_topic".
    제외된 채널은 rank None 으로 목록 끝에 붙는다. 순위 번호와 close_call 은 남은 채널끼리만 계산한다.

    Args:
        topic: 주제 이름.
        store: 저장소.
        keywords: 주제 키워드. 둘 다 None 이면 적합도 1.0.
        min_fit: 이 값 미만이면 뺀다.
        suffix_keywords: 토큰 접미 키워드.
        suffix_exclude: 접미 판정에서 뺄 토큰.
        compete_keywords: 경쟁 주제 키워드(부분 문자열). None 이면 경쟁 판정을 하지 않는다.

    Returns:
        rank · channel_id · title · subscribers · avg_views_recent · total_views_recent · n_used · efficiency ·
        last_upload_at · close_call · fit · dropped 줄 목록.
    """
    entries: dict[str, tuple[ChannelMetrics, dict[str, object], float, float]] = {}
    for cid in store.channels_for_topic(topic, include_graduated=True):
        m = store.latest_metrics(cid)
        if m is None:
            continue
        titles = store.recent_video_titles(cid)
        if keywords is None and suffix_keywords is None:
            fit = 1.0
        else:
            fit = topic_fit(titles, keywords or [], suffix_keywords, suffix_exclude)
        compete = topic_fit(titles, compete_keywords) if compete_keywords else 0.0
        entries[cid] = (m, store.channel_info(cid) or {}, fit, compete)

    newest_day = max((m.asof[:10] for m, _, _, _ in entries.values()), default="")
    kept: list[ChannelMetrics] = []
    reasons: dict[str, str] = {}
    for cid, (m, _, fit, compete) in entries.items():
        if m.asof[:10] != newest_day:
            reasons[cid] = "stale"
        elif store.is_topic_excluded(cid, topic):
            reasons[cid] = "operator_excluded"
        elif fit < min_fit:
            reasons[cid] = "low_fit"
        elif compete > 0 and compete >= fit:
            reasons[cid] = "other_topic"
        else:
            kept.append(m)
    ranked = rank(kept)
    close_ids = {cid for pair in close_calls(ranked) for cid in pair}

    def row(m: ChannelMetrics, position: int | None, reason: str | None) -> dict[str, Any]:
        info, fit = entries[m.channel_id][1], entries[m.channel_id][2]
        return {
            "rank": position,
            "channel_id": m.channel_id,
            "title": info.get("title", ""),
            "subscribers": info.get("subscribers"),
            "avg_views_recent": m.avg_views_recent,
            "total_views_recent": m.total_views_recent,
            "n_used": m.n_used,
            "efficiency": m.efficiency,
            "last_upload_at": m.last_upload_at,
            "close_call": m.channel_id in close_ids,
            "fit": fit,
            "dropped": reason,
        }

    rows = [row(m, pos, None) for pos, m in enumerate(ranked, start=1)]
    rows += [row(m, None, reasons[m.channel_id]) for m in rank([entries[c][0] for c in reasons])]
    return rows


def graduate_topic(
    topic: str,
    store: Store,
    table: list[dict[str, Any]],
    now: str,
    cfg: TrackingConfig,
    protected: set[str],
) -> dict[str, int]:
    """주제의 추적 졸업을 계산해 저장한다 (F21). 졸업 대상은 활성 채널 중에서만 고른다.

    제외 사유(운영자 · 적합도 · 다른 주제)가 처음 보인 시각을 먼저 갱신한 뒤 판정한다.

    Args:
        topic: 주제 이름.
        store: 저장소.
        table: ranking_table 결과(같은 실행의 순위표).
        now: 현재 시각 ISO 8601.
        cfg: 추적 설정.
        protected: 졸업시키지 않을 channel_id 집합.

    Returns:
        사유별 새 졸업 수 {"stale", "excluded", "over_cap"}.
    """
    rows = {str(r["channel_id"]): r for r in table}
    active = store.channels_for_topic(topic)
    for cid in active:
        row = rows.get(cid)
        reason = row["dropped"] if row else None
        if reason in DROP_REASONS:
            store.mark_drop(cid, topic, str(reason), now)
        else:
            store.clear_drop(cid, topic)

    marks = store.drop_marks_for_topic(topic)
    infos: list[TrackInfo] = []
    for cid in active:
        row = rows.get(cid)
        mark = marks.get(cid)
        avg = row["avg_views_recent"] if row else None
        infos.append(
            TrackInfo(
                channel_id=cid,
                last_upload_at=(row["last_upload_at"] or None) if row else None,
                avg_views_recent=None if avg is None else float(avg),
                excluded_reason=mark[0] if mark else None,
                excluded_since=mark[1] if mark else None,
            )
        )
    graduations = select_graduations(
        infos,
        now=now,
        cap=cfg.cap_per_topic,
        stale_days=cfg.stale_days,
        excluded_grace_days=cfg.excluded_grace_days,
        protected=protected,
    )
    counts = {"stale": 0, "excluded": 0, "over_cap": 0}
    for cid, reason in graduations.items():
        store.graduate(cid, topic, reason, now)
        counts[reason] += 1
    return counts


def main(argv: list[str] | None = None) -> int:
    """스냅샷 한 번(또는 --no-fetch 로 순위표만)을 돌리고 저장·출력한다.

    쿼터 사용량은 태평양 날짜 기준으로 저장소에 누적하며, 끝나면(오류 포함) 저장한다.

    Args:
        argv: 명령줄 인자. None 이면 sys.argv.

    Returns:
        종료 코드.
    """
    parser = argparse.ArgumentParser(description="일일 스냅샷과 순위표")
    parser.add_argument("--topic", required=True)
    parser.add_argument("--no-fetch", action="store_true", help="API 없이 저장된 최신 지표로 순위표만")
    parser.add_argument("--no-graduate", action="store_true", help="추적 졸업 계산을 건너뛴다")
    args = parser.parse_args(argv)

    topic_cfg = json.loads((PROJECT_ROOT / "config" / "topics.json").read_text(encoding="utf-8"))[args.topic]
    kwargs = ranking_kwargs(topic_cfg)

    now_dt = datetime.now(UTC)
    now = _iso(now_dt)
    summary_line = "API 호출 없음 (--no-fetch)"
    grad_line = ""
    with Store() as store:
        if not args.no_fetch:
            key = load_env(PROJECT_ROOT / ".env").get("YOUTUBE_API_KEY", "")
            if not key:
                print("중단: .env 에 YOUTUBE_API_KEY 가 없다")
                return 1
            budget = load_budget(store, now_dt)
            client = YouTubeClient(key, budget)
            try:
                summary = run(
                    args.topic,
                    store,
                    client,
                    now,
                    file_roots=[cache_dir() / "raw", cache_dir() / "m0" / "api"],
                )
            finally:
                save_budget(store, budget, now_dt)
            summary_line = (
                f"채널 {summary['channels']} · 실패 {summary['failed']} · 삭제 {summary['purged']} · "
                f"파일 정리 {summary['files']} · 오늘 누적 유닛 {summary['units']}"
            )
        table = ranking_table(args.topic, store, **kwargs)
        if not args.no_fetch and not args.no_graduate and summary["channels"] > 0:
            cfg = load_config(PROJECT_ROOT / "config" / "tracking.json")
            protected = load_protected(cache_dir() / "episodes")
            counts = graduate_topic(args.topic, store, table, now, cfg, protected)
            grad_line = (
                f"졸업 {sum(counts.values())} (stale {counts['stale']} · excluded {counts['excluded']} · "
                f"over_cap {counts['over_cap']}) · 남은 추적 {len(store.channels_for_topic(args.topic))}"
            )
    print(summary_line)
    if grad_line:
        print(grad_line)

    kept = [r for r in table if r["dropped"] is None]
    dropped = [r for r in table if r["dropped"] is not None]
    out_dir = cache_dir() / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"ranking_{args.topic}.json").write_text(
        json.dumps(table[:RANK_ROWS_SHOWN], ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print("순위 avg_views fit 구독자 close 제목")
    for r in kept[:RANK_ROWS_SHOWN]:
        print(
            f"{r['rank']:>3} {r['avg_views_recent'] or '-':>10} {r['fit']:>5.2f} "
            f"{r['subscribers'] or '-':>10} {'*' if r['close_call'] else ' '} {r['title']}"
        )
    print(f"제외한 채널 {len(dropped)}개 (지난 날짜 · 주제 적합도 미달 · 다른 주제 · 운영자 제외)")
    for r in dropped[:DROPPED_ROWS_SHOWN]:
        print(f"    {r['title']} · {r['dropped']} · fit {r['fit']:.2f} · avg {r['avg_views_recent'] or '-'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
