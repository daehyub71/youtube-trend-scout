"""사이트 공개 자료 만들기 (T5-1) — 저장소 · 편 자료 묶음 · 설정을 읽어 site/1 JSON 을 만든다.

네트워크 호출은 없다. 만든 자료는 공개 전 검사(check_site)를 거친 뒤에만 `cache_dir()/site` 에
원자적으로 바꿔 쓴다. 검사에 걸리면 아무것도 쓰지 않는다.

수락 전(ranking_public=false)에는 순위 · 평균 · 계산 키를 내지 않는다(D25 · D28).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pipeline.ego.textnum import strip_contacts
from pipeline.metrics import SHORT_MAX_SEC, close_calls, select_regular
from pipeline.models import ChannelMetrics
from pipeline.paths import cache_dir
from pipeline.publish_check import check_site, public_tags
from pipeline.schema import Episode, EpisodeChannel
from pipeline.schema_io import episode_from_dict, script_from_dict
from pipeline.script_gate import check_script
from pipeline.site_schema import SITE_SCHEMA
from pipeline.snapshot import ranking_kwargs, ranking_table
from pipeline.store import Store
from pipeline.writer import FORBIDDEN_PATH, topic_words_for

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BLURB_MAX = 80
DESCRIPTION_MAX = 1000
SERIES_DAYS = 30
SERIES_MAX = 30
RECENT_MAX = 20
POPULAR_MAX = 3
CRITERIA_METRIC = "최근 공개 일반 영상 10편 총 조회수"
CRITERIA_EXCLUDE = "쇼츠 · 진행 중 라이브 제외, 지난 방송 포함"
CRITERIA_TARGET = "본인이 밝힌 표현 + 운영자 확인"
CHANNEL_URL_PREFIX = "https://www.youtube.com/channel/"
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

Files = dict[str, Any]
Allowed = dict[str, set[str]]


def _channel_url(channel_id: str) -> str:
    """채널 홈 주소."""
    return CHANNEL_URL_PREFIX + channel_id


def _blurb(description: str) -> str:
    """소개 글에서 연락처를 지운 뒤 첫 비어 있지 않은 줄을 80자 이내로 자른다."""
    for line in strip_contacts(description).splitlines():
        text = line.strip()
        if text:
            return text[:BLURB_MAX]
    return ""


def _video_lite(video: Any) -> dict[str, str]:
    """영상 한 편의 최소 정보(미리보기 그림은 웹이 주소로 부른다)."""
    return {"video_id": video.video_id, "title": video.title, "published_at": video.published_at}


def _video_with_views(video: Any) -> dict[str, Any]:
    """조회수 · 쇼츠 여부가 붙은 영상(metrics 와 같은 길이 기준)."""
    return {
        **_video_lite(video),
        "views": video.views,
        "is_short": video.duration_sec <= SHORT_MAX_SEC,
    }


def _summary(store: Store, channel_id: str, title_hint: str) -> dict[str, Any]:
    """목록 한 줄의 공통 칸(순위 · 계산 칸은 호출한 쪽에서 더한다).

    Args:
        store: 저장소.
        channel_id: 채널 ID.
        title_hint: 저장소에 제목이 없을 때 쓸 이름.

    Returns:
        ChannelSummary 모양의 사전.
    """
    info = store.channel_info(channel_id) or {}
    snap = store.latest_channel_snapshot(channel_id)
    videos = store.latest_video_snapshots(channel_id)
    metrics = store.latest_metrics(channel_id)
    avatar = store.avatar_url(channel_id)
    return {
        "channel_id": channel_id,
        "title": str(info.get("title") or title_hint),
        "handle": str(info.get("handle") or ""),
        "url": _channel_url(channel_id),
        "avatar_url": avatar or None,
        "blurb": _blurb(str(info.get("description") or "")),
        "subscribers": None if snap is None else snap[0],
        "total_views": 0 if snap is None else snap[1],
        "long_count": 0 if metrics is None else metrics.long_count,
        "short_count": 0 if metrics is None else metrics.short_count,
        # 첫 영상은 업로드 전체를 본 편 자료에서만 채운다(_fill_first_video). 최근 스냅샷으로는 알 수 없다.
        "first_video_at": None,
        "last_upload_at": (metrics.last_upload_at or None) if metrics is not None else None,
        "latest_video": _video_lite(videos[0]) if videos else None,
        "attributes": [
            {"attr": t["attr"], "value": t["value"], "label": t["label"], "evidence": t["evidence"]}
            for t in public_tags(store, channel_id)
        ],
    }


def _ranking_extras(
    rank_no: int,
    avg: int | None,
    total: int | None,
    n_used: int,
    partners: list[str],
    interval: float | None,
) -> dict[str, Any]:
    """수락 뒤에만 붙는 순위 칸(순위 기준은 총 조회수, 평균은 참고 칸)."""
    extras: dict[str, Any] = {
        "rank": rank_no,
        "avg_views_recent": int(avg or 0),
        "total_views_recent": int(total or 0),
        "n_used": n_used,
        "close_call_with": partners,
    }
    if interval is not None:
        extras["upload_interval_days"] = interval
    return extras


def _partner_map(ranked: list[ChannelMetrics]) -> dict[str, list[str]]:
    """평균 차이 5% 이내 이웃을 채널별로 모은다."""
    partners: dict[str, list[str]] = {}
    for upper, lower in close_calls(ranked):
        partners.setdefault(upper, []).append(lower)
        partners.setdefault(lower, []).append(upper)
    return partners


def _topic_channels(
    store: Store, topic: str, cfg: dict[str, Any], ranking_public: bool
) -> list[dict[str, Any]]:
    """주제의 공개 채널 줄(차단 · 제외 빼고, 순위 순서)."""
    rows = ranking_table(topic, store, **ranking_kwargs(cfg))
    kept = [r for r in rows if r["dropped"] is None and not store.is_blocked(str(r["channel_id"]))]
    # 30일 넘게 갱신 안 돼 API 글(이름 · 소개)을 지운 채널은 싣지 않는다(API 정책, purge_older_than).
    kept = [r for r in kept if (store.channel_info(str(r["channel_id"])) or {}).get("title")]
    metrics = [m for m in (store.latest_metrics(str(r["channel_id"])) for r in kept) if m is not None]
    partners = _partner_map(metrics)
    out: list[dict[str, Any]] = []
    for position, row in enumerate(kept, start=1):
        cid = str(row["channel_id"])
        entry = _summary(store, cid, str(row["title"]))
        if ranking_public:
            m = store.latest_metrics(cid)
            entry.update(
                _ranking_extras(
                    position,
                    row["avg_views_recent"],
                    row["total_views_recent"],
                    int(row["n_used"]),
                    partners.get(cid, []),
                    None if m is None else m.upload_interval_days,
                )
            )
        out.append(entry)
    return out


def _episode_channels(
    store: Store, channels: list[EpisodeChannel], ranking_public: bool, allowed: set[str]
) -> list[dict[str, Any]]:
    """편 자료의 채널 줄(차단 빼고, 수락 전 가나다 · 수락 뒤 순위 순)."""
    out: list[dict[str, Any]] = []
    for c in channels:
        if store.is_blocked(c.channel_id):
            continue
        entry = _summary(store, c.channel_id, c.title)
        if ranking_public:
            partners = [p for p in c.close_call_with if p in allowed]
            entry.update(
                _ranking_extras(
                    c.rank,
                    c.avg_views_recent,
                    c.total_views_recent,
                    c.n_used,
                    partners,
                    c.upload_interval_days,
                )
            )
        out.append(entry)
    return out


def _sort_rows(rows: list[dict[str, Any]], ranking_public: bool) -> list[dict[str, Any]]:
    """수락 전에는 가나다(이름) 순, 수락 뒤에는 순위 순."""
    if ranking_public:
        return sorted(rows, key=lambda r: int(r["rank"]))
    return sorted(rows, key=lambda r: str(r["title"]))


def _series(store: Store, channel_id: str, asof: str) -> list[dict[str, Any]]:
    """최근 30일 안의 날짜별 마지막 채널 스냅샷(날짜 오름차순, 최대 30점)."""
    asof_dt = datetime.strptime(asof, TIME_FORMAT)
    since = (asof_dt - timedelta(days=SERIES_DAYS)).strftime(TIME_FORMAT)
    by_day: dict[str, dict[str, Any]] = {}
    for taken_at, subscribers, total in store.channel_snapshot_series(channel_id, since):
        by_day[taken_at[:10]] = {"date": taken_at[:10], "subscribers": subscribers, "total_views": total}
    return [by_day[d] for d in sorted(by_day)][-SERIES_MAX:]


def _channel_file(
    store: Store,
    channel_id: str,
    asof: str,
    topics_of: list[str],
    episodes_of: list[dict[str, str]],
) -> dict[str, Any]:
    """채널 상세 파일 한 개(순위 칸은 넣지 않는다)."""
    data = _summary(store, channel_id, channel_id)
    videos = store.latest_video_snapshots(channel_id)
    regular = select_regular(videos, None)
    popular = sorted(regular, key=lambda v: v.views, reverse=True)[:POPULAR_MAX]
    info = store.channel_info(channel_id) or {}
    data.update(
        {
            "schema": SITE_SCHEMA,
            "description": strip_contacts(str(info.get("description") or ""))[:DESCRIPTION_MAX],
            "topics": topics_of,
            "episodes": episodes_of,
            "series": _series(store, channel_id, asof),
            "recent_videos": [_video_with_views(v) for v in videos if not v.is_live][:RECENT_MAX],
            "popular_videos": [_video_with_views(v) for v in popular],
        }
    )
    return data


def build_site(
    store: Store,
    *,
    episodes: dict[str, Any],
    topics: dict[str, Any],
    catalog: dict[str, Any],
    ranking_public: bool,
    bundles: dict[str, Episode],
    now: str,
    intros: dict[str, dict[str, str]] | None = None,
) -> tuple[Files, Allowed]:
    """사이트 전체 자료를 만든다(검사 전).

    주제 채널 집합은 ranking_table 에서 제외(dropped) · 차단이 아닌 채널이다(D30).
    편 채널 집합은 편 자료 묶음의 channels + reserve 에서 차단을 뺀 것이다.

    Args:
        store: 저장소.
        episodes: config/episodes.json 사전.
        topics: config/topics.json 사전(주제 채널 집합 계산용).
        catalog: config/topic_catalog.json 사전(분야 · 주제 목록).
        ranking_public: 수락 뒤 모드 여부.
        bundles: 편 키 → 편 자료 묶음(없는 편은 빠진다).
        now: 생성 시각 ISO 8601.
        intros: load_intros 결과(편 키 → 채널 ID → 소개 글). None 이면 소개 글을 싣지 않는다.

    Returns:
        (상대 경로 → 자료, 상대 경로 → 그 파일에 나와도 되는 channel_id 집합).
    """
    files: Files = {}
    allowed: Allowed = {}
    site_asof = store.latest_snapshot_time() or now

    topic_sets: dict[str, set[str]] = {}
    topic_rows: dict[str, list[dict[str, Any]]] = {}
    for topic in catalog["topics"]:
        key = str(topic["key"])
        if key not in topics:
            continue
        rows = _sort_rows(_topic_channels(store, key, topics[key], ranking_public), ranking_public)
        if not rows:
            continue
        topic_rows[key] = rows
        topic_sets[key] = {str(r["channel_id"]) for r in rows}

    episode_entries: list[dict[str, Any]] = []
    episode_sets: dict[str, set[str]] = {}
    episode_meta: dict[str, dict[str, Any]] = {}
    for ep_key, bundle in bundles.items():
        cfg = episodes[ep_key]
        allowed_ids = {c.channel_id for c in bundle.channels + bundle.reserve}
        top = _sort_rows(
            _episode_channels(store, bundle.channels, ranking_public, allowed_ids), ranking_public
        )
        reserve = _sort_rows(
            _episode_channels(store, bundle.reserve, ranking_public, allowed_ids), ranking_public
        )
        members = {str(c["channel_id"]) for c in top + reserve}
        episode_sets[ep_key] = members
        title = str(cfg.get("title") or bundle.title)
        target = str(cfg.get("conditions_text") or CRITERIA_TARGET)
        episode_meta[ep_key] = {
            "title": title, "topic": str(cfg["topic"]), "top": top, "reserve": reserve, "target": target,
        }
        episode_entries.append(
            {
                "key": ep_key,
                "title": title,
                "topic": str(cfg["topic"]),
                "asof": bundle.asof,
                "channel_count": len(top),
            }
        )

    # 편 설정에 나중에 넣은 편이 최신 편 — 사이트 목록 · 홈 「최신 TOP10 편」은 최신부터.
    episode_entries.reverse()

    topic_entries: list[dict[str, Any]] = []
    for topic in catalog["topics"]:
        key = str(topic["key"])
        count = len(topic_rows.get(key, []))
        active = count >= 1
        topic_entries.append(
            {
                "key": key,
                "label": str(topic["label"]),
                "field": str(topic["field"]),
                "bg": str(topic["bg"]),
                "status": "active" if active else "planned",
                "channel_count": count if active else 0,
                "asof": site_asof if active else None,
            }
        )
        if active:
            files[f"topics/{key}.json"] = {
                "schema": SITE_SCHEMA,
                "key": key,
                "label": str(topic["label"]),
                "field": str(topic["field"]),
                "bg": str(topic["bg"]),
                "asof": site_asof,
                "channels": topic_rows[key],
            }
            allowed[f"topics/{key}.json"] = topic_sets[key]

    for ep_key, meta in episode_meta.items():
        files[f"episodes/{ep_key}.json"] = {
            "schema": SITE_SCHEMA,
            "key": ep_key,
            "title": meta["title"],
            "topic": meta["topic"],
            "asof": bundles[ep_key].asof,
            "criteria": {
                "metric": CRITERIA_METRIC,
                "exclude": CRITERIA_EXCLUDE,
                "target": meta["target"],
            },
            "channels": meta["top"],
            "reserve": meta["reserve"],
        }
        allowed[f"episodes/{ep_key}.json"] = episode_sets[ep_key]

    files["site.json"] = {
        "schema": SITE_SCHEMA,
        "generated_at": now,
        "asof": site_asof,
        "ranking_public": ranking_public,
        "fields": [{"key": f["key"], "label": f["label"]} for f in catalog["fields"]],
        "topics": topic_entries,
        "episodes": episode_entries,
    }
    allowed["site.json"] = set()

    all_ids = sorted(set().union(*topic_sets.values(), *episode_sets.values()) if (topic_sets or episode_sets) else set())
    for cid in all_ids:
        topics_of = [k for k in topic_sets if cid in topic_sets[k]]
        episodes_of = []
        for k, members in episode_sets.items():
            if cid not in members:
                continue
            row: dict[str, str] = {"key": k, "title": episode_meta[k]["title"]}
            intro = (intros or {}).get(k, {}).get(cid)
            if intro:
                row["intro"] = intro
            episodes_of.append(row)
        files[f"channels/{cid}.json"] = _channel_file(store, cid, site_asof, topics_of, episodes_of)
        allowed[f"channels/{cid}.json"] = {cid}
    _fill_first_video(files, _first_video_map(bundles))
    return files, allowed


def _first_video_map(bundles: dict[str, Episode]) -> dict[str, str]:
    """편 자료 묶음(업로드 전체 조회)에서 채널별 첫 영상 공개일을 모은다. 여러 편이면 가장 이른 날."""
    out: dict[str, str] = {}
    for bundle in bundles.values():
        for c in bundle.channels + bundle.reserve:
            if c.first_video_at and (c.channel_id not in out or c.first_video_at < out[c.channel_id]):
                out[c.channel_id] = c.first_video_at
    return out


def _fill_first_video(files: Files, first_map: dict[str, str]) -> None:
    """모든 채널 줄 · 채널 파일의 first_video_at 을 편 자료 값으로 채운다(없으면 null 그대로)."""
    for path, data in files.items():
        if path.startswith("channels/"):
            rows: list[dict[str, Any]] = [data]
        elif path.startswith("topics/"):
            rows = data["channels"]
        elif path.startswith("episodes/"):
            rows = data["channels"] + data["reserve"]
        else:
            continue
        for row in rows:
            row["first_video_at"] = first_map.get(str(row["channel_id"]))


def load_bundles(root: Path, episodes: dict[str, Any]) -> tuple[dict[str, Episode], list[str]]:
    """편 자료 묶음을 읽는다. 파일이 없는 편은 missing 목록에 넣고 건너뛴다.

    Args:
        root: 편 자료 폴더(cache_dir()/"episodes").
        episodes: config/episodes.json 사전.

    Returns:
        (편 키 → 편 자료, 파일이 없는 편 키 목록).
    """
    bundles: dict[str, Episode] = {}
    missing: list[str] = []
    for key in episodes:
        path = root / key / "episode.json"
        if not path.is_file():
            missing.append(key)
            continue
        bundles[key] = episode_from_dict(json.loads(path.read_text(encoding="utf-8")))
    return bundles, missing


def load_intros(root: Path, bundles: dict[str, Episode]) -> dict[str, dict[str, str]]:
    """편마다 검사 게이트를 통과한 카드의 소개 글(body)을 채널 ID별로 모은다.

    편 폴더에 script.json · context.json 이 모두 있어야 한다(없거나 읽을 수 없으면 그 편은 빈 사전).
    check_script 가 문제를 하나도 내지 않은 채널의 body 만 싣고, 연락처는 지운다.

    Args:
        root: 편 자료 폴더(cache_dir()/"episodes").
        bundles: load_bundles 결과(편 키 → 편 자료).

    Returns:
        편 키 → {채널 ID: 소개 글}. 통과한 카드가 없는 편도 빈 사전으로 든다.
    """
    forbidden: dict[str, list[str]] = json.loads(FORBIDDEN_PATH.read_text(encoding="utf-8"))
    out: dict[str, dict[str, str]] = {}
    for key, ep in bundles.items():
        out[key] = {}
        script_path = root / key / "script.json"
        context_path = root / key / "context.json"
        if not (script_path.is_file() and context_path.is_file()):
            continue
        try:
            script = script_from_dict(json.loads(script_path.read_text(encoding="utf-8")))
            context = json.loads(context_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, KeyError, TypeError):
            continue
        issues = check_script(script, ep, context, forbidden, topic_words=topic_words_for(key))
        for card in script.cards:
            body = card.body.strip()
            if body and issues.get(card.channel_id) == []:
                out[key][card.channel_id] = strip_contacts(body)
    return out


def _write_atomic(files: Files, out_dir: Path) -> None:
    """임시 폴더에 다 쓴 뒤 out_dir 과 바꿔 치운다. 중간에 실패하면 옛 출력을 되돌린다."""
    parent = out_dir.parent
    parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".site-new-", dir=parent))
    backup = parent / f".{out_dir.name}-old"
    try:
        for rel, data in files.items():
            target = tmp / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        if backup.exists():
            shutil.rmtree(backup)
        had_old = out_dir.exists()
        if had_old:
            os.replace(out_dir, backup)
        try:
            os.replace(tmp, out_dir)
        except BaseException:
            if had_old:
                os.replace(backup, out_dir)
            raise
        if had_old:
            shutil.rmtree(backup)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def publish_site(
    files: Files,
    store: Store,
    allowed: Allowed,
    ranking_public: bool,
    out_dir: Path | None,
) -> list[str]:
    """공개 전 검사를 하고, 통과하면 out_dir 에 원자적으로 쓴다.

    Args:
        files: build_site 결과.
        store: 저장소(공개 태그 조회용).
        allowed: build_site 결과의 허용 채널 집합.
        ranking_public: 수락 뒤 모드 여부.
        out_dir: 쓸 폴더. None 이면 검사만 한다(--dry-run).

    Returns:
        문제 문구 목록. 비어 있으면 통과(out_dir 이 있으면 그때 쓴다).
    """
    problems = check_site(files, store, allowed, ranking_public)
    if problems or out_dir is None:
        return problems
    _write_atomic(files, out_dir)
    return []


def _channel_ids(node: Any) -> set[str]:
    """자료 안의 모든 channel_id 값(리포트 허용 목록용)."""
    found: set[str] = set()
    if isinstance(node, dict):
        cid = node.get("channel_id")
        if isinstance(cid, str):
            found.add(cid)
        for value in node.values():
            found |= _channel_ids(value)
    elif isinstance(node, list):
        for value in node:
            found |= _channel_ids(value)
    return found


def load_reports(folder: Path) -> tuple[Files, Allowed]:
    """월간호 자료(CACHE/reports/monthly)를 사이트 출력 항목으로 읽는다(T7-17 · 계약 monthly_contract).

    monthly/index.json → reports/index.json, monthly/<YYYY-MM>/<topic>.json → reports/<YYYY-MM>/<topic>.json.
    주간 파일(<주>.json)은 내보내지 않는다. 각 호에 나와도 되는 채널은 그 파일 안의 channel_id 전부다.
    monthly 폴더가 없으면 빈 사전.

    Args:
        folder: CACHE/reports 폴더(그 아래 monthly/ 를 읽는다).

    Returns:
        (상대 경로 → 자료, 상대 경로 → 허용 channel_id 집합).
    """
    files: Files = {}
    allowed: Allowed = {}
    monthly = folder / "monthly"
    if not monthly.is_dir():
        return files, allowed
    index = monthly / "index.json"
    if index.is_file():
        files["reports/index.json"] = json.loads(index.read_text(encoding="utf-8"))
    for month_dir in sorted(p for p in monthly.iterdir() if p.is_dir()):
        for path in sorted(month_dir.glob("*.json")):
            rel = f"reports/{month_dir.name}/{path.name}"
            data = json.loads(path.read_text(encoding="utf-8"))
            files[rel] = data
            allowed[rel] = _channel_ids(data)
    return files, allowed


def _load_config(name: str) -> dict[str, Any]:
    """config 폴더의 JSON 을 읽는다(없으면 FileNotFoundError)."""
    data: dict[str, Any] = json.loads((PROJECT_ROOT / "config" / name).read_text(encoding="utf-8"))
    return data


def _summary_lines(files: Files, out_dir: Path, dry_run: bool) -> list[str]:
    """그룹별 개수만 담은 요약 줄(채널 이름 · ID 는 넣지 않는다)."""
    index = files["site.json"]
    active = sum(1 for t in index["topics"] if t["status"] == "active")
    lines = [
        f"색인 site.json · 주제 {len(index['topics'])}개(활성 {active}) · 편 {len(index['episodes'])}개",
    ]
    for path, data in files.items():
        if path.startswith("topics/"):
            lines.append(f"주제 {data['key']}: 채널 {len(data['channels'])}개")
    for path, data in files.items():
        if path.startswith("episodes/"):
            lines.append(f"편 {data['key']}: 출연 {len(data['channels'])} · 예비 {len(data['reserve'])}")
    channel_files = sum(1 for p in files if p.startswith("channels/"))
    lines.append(f"채널 파일 {channel_files}개")
    target = "쓰지 않음(--dry-run)" if dry_run else "쓰기 완료"
    lines.append(f"출력 폴더 {out_dir} — {target}")
    return lines


def output_mode(site_cfg: dict[str, Any], ranked_preview: bool) -> tuple[bool, str]:
    """순위 공개 여부와 내보낼 폴더 이름을 정한다.

    Args:
        site_cfg: config/site.json 읽은 값.
        ranked_preview: 운영자 미리보기용으로 순위를 켜고 따로 쓸지 여부.

    Returns:
        (ranking_public, 캐시 아래 폴더 이름).
    """
    if ranked_preview:
        return True, "site-preview"
    return bool(site_cfg.get("ranking_public", False)), "site"


def main(argv: list[str] | None = None) -> int:
    """사이트 자료를 만들고 검사한 뒤 쓴다. API 호출은 없다.

    Args:
        argv: 명령줄 인자. None 이면 sys.argv.

    Returns:
        0 성공, 1 공개 전 검사 실패, 2 입력 없음.
    """
    parser = argparse.ArgumentParser(description="사이트 공개 자료 만들기(API 호출 없음)")
    parser.add_argument("--dry-run", action="store_true", help="만들고 검사만 하고 쓰지 않는다")
    parser.add_argument(
        "--ranked-preview",
        action="store_true",
        help="운영자 미리보기용 — 순위를 켜고 site-preview 폴더에 쓴다(공개 배포에 쓰지 않는다)",
    )
    args = parser.parse_args(argv)

    db_path = cache_dir() / "db.sqlite"
    if not db_path.is_file():
        print(f"중단: 저장소 파일이 없다 ({db_path.name})")
        return 2
    try:
        episodes = _load_config("episodes.json")
        topics = _load_config("topics.json")
        catalog = _load_config("topic_catalog.json")
        site_cfg = _load_config("site.json")
    except FileNotFoundError as err:
        print(f"중단: 설정 파일이 없다 ({Path(str(err.filename)).name})")
        return 2

    bundles, missing = load_bundles(cache_dir() / "episodes", episodes)
    if missing:
        print(f"건너뜀: 편 자료 묶음이 없는 편 {len(missing)}개")
    intros = load_intros(cache_dir() / "episodes", bundles)
    ranking_public, folder = output_mode(site_cfg, args.ranked_preview)
    out_dir = cache_dir() / folder
    with Store(db_path) as store:
        files, allowed = build_site(
            store,
            episodes=episodes,
            topics=topics,
            catalog=catalog,
            ranking_public=ranking_public,
            bundles=bundles,
            now=datetime.now(UTC).strftime(TIME_FORMAT),
            intros=intros,
        )
        report_files, report_allowed = load_reports(cache_dir() / "reports")
        files.update(report_files)
        allowed.update(report_allowed)
        problems = publish_site(files, store, allowed, ranking_public, None if args.dry_run else out_dir)
    if problems:
        print(f"공개 전 검사 실패 {len(problems)}건 — 아무것도 쓰지 않았다")
        for problem in problems[:50]:
            print(f"  {problem}")
        return 1
    for line in _summary_lines(files, out_dir, args.dry_run):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
