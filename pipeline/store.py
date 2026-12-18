"""SQLite 저장소 — 채널 · 주제 연결 · 스냅샷 · 지표 · 차단 목록.

모든 시각은 함수가 만들지 않고 인자로 받는다(ISO 8601 UTC 문자열).
시각이 전부 같은 형식이라 문자열 비교로 기간을 자른다.
"""

from __future__ import annotations

import json
import pathlib
import sqlite3
from dataclasses import asdict
from datetime import datetime, timedelta
from types import TracebackType
from typing import Self

from pipeline.attributes import SelfTag
from pipeline.models import ChannelMetrics, ChannelStats, VideoStats
from pipeline.paths import cache_dir

_SCHEMA = """
CREATE TABLE IF NOT EXISTS channels (
    channel_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    handle TEXT NOT NULL,
    description TEXT NOT NULL,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    source TEXT NOT NULL,
    avatar_url TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS channel_topics (
    channel_id TEXT NOT NULL,
    topic TEXT NOT NULL,
    query TEXT NOT NULL,
    found_at TEXT NOT NULL,
    PRIMARY KEY (channel_id, topic)
);
CREATE TABLE IF NOT EXISTS channel_snapshots (
    channel_id TEXT NOT NULL,
    taken_at TEXT NOT NULL,
    subscribers INTEGER,
    view_count INTEGER NOT NULL,
    video_count INTEGER NOT NULL,
    PRIMARY KEY (channel_id, taken_at)
);
CREATE TABLE IF NOT EXISTS video_snapshots (
    video_id TEXT NOT NULL,
    channel_id TEXT NOT NULL,
    taken_at TEXT NOT NULL,
    title TEXT NOT NULL,
    published_at TEXT NOT NULL,
    duration_sec INTEGER NOT NULL,
    views INTEGER NOT NULL,
    likes INTEGER,
    comments INTEGER,
    is_live INTEGER NOT NULL,
    was_stream INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (video_id, taken_at)
);
CREATE TABLE IF NOT EXISTS metrics (
    channel_id TEXT NOT NULL,
    asof TEXT NOT NULL,
    json TEXT NOT NULL,
    PRIMARY KEY (channel_id, asof)
);
CREATE TABLE IF NOT EXISTS blocklist (
    channel_id TEXT PRIMARY KEY,
    reason TEXT NOT NULL,
    added_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS attr_tags (
    channel_id TEXT NOT NULL,
    attr TEXT NOT NULL,
    value TEXT NOT NULL,
    evidence TEXT NOT NULL,
    source_field TEXT NOT NULL,
    found_at TEXT NOT NULL,
    status TEXT NOT NULL,
    PRIMARY KEY (channel_id, attr, value)
);
CREATE TABLE IF NOT EXISTS eligibility (
    channel_id TEXT NOT NULL,
    episode_key TEXT NOT NULL,
    status TEXT NOT NULL,
    note TEXT NOT NULL,
    decided_at TEXT NOT NULL,
    PRIMARY KEY (channel_id, episode_key)
);
CREATE TABLE IF NOT EXISTS topic_exclusions (
    channel_id TEXT NOT NULL,
    topic TEXT NOT NULL,
    reason TEXT NOT NULL,
    decided_at TEXT NOT NULL,
    PRIMARY KEY (channel_id, topic)
);
CREATE TABLE IF NOT EXISTS topic_graduations (
    channel_id TEXT NOT NULL,
    topic TEXT NOT NULL,
    reason TEXT NOT NULL,
    graduated_at TEXT NOT NULL,
    PRIMARY KEY (channel_id, topic)
);
CREATE TABLE IF NOT EXISTS topic_drop_marks (
    channel_id TEXT NOT NULL,
    topic TEXT NOT NULL,
    reason TEXT NOT NULL,
    since TEXT NOT NULL,
    PRIMARY KEY (channel_id, topic)
);
CREATE TABLE IF NOT EXISTS episode_results (
    episode_key TEXT NOT NULL,
    video_id TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    views INTEGER NOT NULL,
    PRIMARY KEY (episode_key, recorded_at)
);
"""

_TAG_STATUSES = ("auto", "rejected")
_ELIGIBILITY_STATUSES = ("target", "skip")

# 30일 롤링 삭제 대상 표(API 자료). metrics 는 가공 값이라 지우지 않는다.
_PURGE_TABLES = ("channel_snapshots", "video_snapshots")
# 편 성과(episode_results) 보존 일수.
PURGE_DAYS = 30


class Store:
    """유튜브 트렌드 저장소. 컨텍스트 관리자로 쓸 수 있다."""

    def __init__(self, path: pathlib.Path | None = None) -> None:
        """저장소를 열고 스키마가 없으면 만든다.

        Args:
            path: SQLite 파일 경로. None 이면 ``cache_dir()/db.sqlite``.
        """
        if path is None:
            path = cache_dir() / "db.sqlite"
        self._conn: sqlite3.Connection = sqlite3.connect(str(path))
        self._conn.executescript(_SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        """옛 DB 에 빠진 열을 채운다. 열이 이미 있으면 아무 일도 하지 않는다."""
        cols = {str(r[1]) for r in self._conn.execute("PRAGMA table_info(video_snapshots)")}
        if "was_stream" not in cols:
            self._conn.execute(
                "ALTER TABLE video_snapshots ADD COLUMN was_stream INTEGER NOT NULL DEFAULT 0"
            )
            self._conn.commit()
        chan_cols = {str(r[1]) for r in self._conn.execute("PRAGMA table_info(channels)")}
        if "avatar_url" not in chan_cols:
            self._conn.execute("ALTER TABLE channels ADD COLUMN avatar_url TEXT NOT NULL DEFAULT ''")
            self._conn.commit()

    def close(self) -> None:
        """연결을 닫는다."""
        self._conn.close()

    def __enter__(self) -> Self:
        """컨텍스트 진입 시 자기 자신을 돌려준다."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """컨텍스트 종료 시 연결을 닫는다."""
        self.close()

    def upsert_channel(
        self,
        channel_id: str,
        title: str,
        handle: str,
        description: str,
        source: str,
        now: str,
        avatar_url: str = "",
    ) -> bool:
        """채널을 넣거나 갱신한다.

        새 채널이면 first_seen · last_seen 을 ``now`` 로 넣는다. 기존 채널이면
        first_seen 은 그대로 두고 last_seen · 제목 · 소개만 갱신한다.

        Args:
            channel_id: 채널 ID ("UC...").
            title: 채널 이름.
            handle: 핸들("@handle"), 없으면 "".
            description: 채널 소개 글(연락처는 호출 전에 지운다).
            source: 발견 경로 표시(예: "ego", "api").
            now: 현재 시각 ISO 8601.
            avatar_url: 채널 그림 주소. 빈 값이면 저장된 그림을 그대로 둔다.

        Returns:
            새 채널이면 True, 기존 채널이면 False.
        """
        existed = (
            self._conn.execute(
                "SELECT 1 FROM channels WHERE channel_id = ?", (channel_id,)
            ).fetchone()
            is not None
        )
        if existed:
            self._conn.execute(
                "UPDATE channels SET title = ?, description = ?, last_seen = ?, "
                "handle = CASE WHEN ? = '' THEN handle ELSE ? END, "
                "avatar_url = CASE WHEN ? = '' THEN avatar_url ELSE ? END WHERE channel_id = ?",
                (title, description, now, handle, handle, avatar_url, avatar_url, channel_id),
            )
        else:
            self._conn.execute(
                "INSERT INTO channels "
                "(channel_id, title, handle, description, first_seen, last_seen, source, avatar_url) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (channel_id, title, handle, description, now, now, source, avatar_url),
            )
        self._conn.commit()
        return not existed

    def link_topic(self, channel_id: str, topic: str, query: str, now: str) -> None:
        """채널을 주제에 연결한다. 같은 연결이 있으면 무시한다.

        Args:
            channel_id: 채널 ID.
            topic: 주제 이름.
            query: 이 채널을 찾은 검색어.
            now: 연결 시각 ISO 8601.
        """
        self._conn.execute(
            "INSERT OR IGNORE INTO channel_topics (channel_id, topic, query, found_at) "
            "VALUES (?, ?, ?, ?)",
            (channel_id, topic, query, now),
        )
        self._conn.commit()

    def add_channel_snapshot(self, stats: ChannelStats, taken_at: str) -> None:
        """채널 통계 스냅샷을 넣는다. 같은 채널·시각이면 덮어쓴다.

        Args:
            stats: YouTube Data API 채널 통계.
            taken_at: 수집 시각 ISO 8601.
        """
        self._conn.execute(
            "INSERT OR REPLACE INTO channel_snapshots "
            "(channel_id, taken_at, subscribers, view_count, video_count) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                stats.channel_id,
                taken_at,
                stats.subscribers,
                stats.view_count,
                stats.video_count,
            ),
        )
        self._conn.commit()

    def add_video_snapshots(self, videos: list[VideoStats], taken_at: str) -> None:
        """영상 통계 스냅샷을 넣는다. 같은 영상·시각이면 덮어쓴다.

        Args:
            videos: YouTube Data API 영상 통계 목록.
            taken_at: 수집 시각 ISO 8601.
        """
        self._conn.executemany(
            "INSERT OR REPLACE INTO video_snapshots "
            "(video_id, channel_id, taken_at, title, published_at, duration_sec, "
            "views, likes, comments, is_live, was_stream) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    v.video_id,
                    v.channel_id,
                    taken_at,
                    v.title,
                    v.published_at,
                    v.duration_sec,
                    v.views,
                    v.likes,
                    v.comments,
                    int(v.is_live),
                    int(v.was_stream),
                )
                for v in videos
            ],
        )
        self._conn.commit()

    def save_metrics(self, m: ChannelMetrics) -> None:
        """채널 지표를 저장한다. 같은 채널·asof 면 덮어쓴다.

        Args:
            m: 저장할 지표.
        """
        self._conn.execute(
            "INSERT OR REPLACE INTO metrics (channel_id, asof, json) VALUES (?, ?, ?)",
            (m.channel_id, m.asof, json.dumps(asdict(m), ensure_ascii=False)),
        )
        self._conn.commit()

    def latest_metrics(self, channel_id: str) -> ChannelMetrics | None:
        """채널의 가장 최근 지표를 돌려준다.

        Args:
            channel_id: 채널 ID.

        Returns:
            asof 가 가장 최근인 지표, 없으면 None.
        """
        row = self._conn.execute(
            "SELECT json FROM metrics WHERE channel_id = ? ORDER BY asof DESC LIMIT 1",
            (channel_id,),
        ).fetchone()
        if row is None:
            return None
        data: dict[str, object] = json.loads(row[0])
        return ChannelMetrics(
            channel_id=str(data["channel_id"]),
            asof=str(data["asof"]),
            avg_views_recent=_opt_int(data.get("avg_views_recent")),
            n_used=int(str(data["n_used"])),
            total_views_recent=_opt_int(data.get("total_views_recent")),
            video_ids=[str(x) for x in _as_list(data.get("video_ids"))],
            efficiency=_opt_float(data.get("efficiency")),
            upload_interval_days=_opt_float(data.get("upload_interval_days")),
            top_video_id=str(data.get("top_video_id", "")),
            top_video_views=int(str(data.get("top_video_views", 0))),
            last_upload_at=str(data.get("last_upload_at", "")),
            long_count=int(str(data.get("long_count", 0))),
            short_count=int(str(data.get("short_count", 0))),
        )

    def channels_for_topic(self, topic: str, include_graduated: bool = False) -> list[str]:
        """주제에 연결된 채널 ID 를 정렬해 돌려준다. 차단된 채널은 뺀다.

        졸업한 채널(topic_graduations)은 기본으로 뺀다. 일일 스냅샷만 기본값을 쓰고,
        순위 · 검토 · 요약처럼 전체가 필요한 곳은 include_graduated=True 를 준다.

        Args:
            topic: 주제 이름.
            include_graduated: True 면 졸업한 채널도 넣는다.

        Returns:
            channel_id 오름차순 목록.
        """
        sql = (
            "SELECT channel_id FROM channel_topics "
            "WHERE topic = ? AND channel_id NOT IN (SELECT channel_id FROM blocklist)"
        )
        if not include_graduated:
            sql += " AND channel_id NOT IN (SELECT channel_id FROM topic_graduations WHERE topic = ?)"
        sql += " ORDER BY channel_id"
        params: tuple[str, ...] = (topic,) if include_graduated else (topic, topic)
        rows = self._conn.execute(sql, params).fetchall()
        return [str(r[0]) for r in rows]

    def graduate(self, channel_id: str, topic: str, reason: str, now: str) -> None:
        """채널을 주제의 추적에서 졸업시킨다(일일 스냅샷 대상에서 뺀다). 같은 연결이면 덮어쓴다.

        Args:
            channel_id: 채널 ID.
            topic: 주제 이름.
            reason: 졸업 사유("stale" · "excluded" · "over_cap").
            now: 졸업 시각 ISO 8601.
        """
        self._conn.execute(
            "INSERT OR REPLACE INTO topic_graduations (channel_id, topic, reason, graduated_at) "
            "VALUES (?, ?, ?, ?)",
            (channel_id, topic, reason, now),
        )
        self._conn.commit()

    def clear_graduation(self, channel_id: str, topic: str) -> None:
        """졸업을 지운다. 발굴에서 다시 연결된 채널에 쓴다.

        Args:
            channel_id: 채널 ID.
            topic: 주제 이름.
        """
        self._conn.execute(
            "DELETE FROM topic_graduations WHERE channel_id = ? AND topic = ?",
            (channel_id, topic),
        )
        self._conn.commit()

    def graduated_for_topic(self, topic: str) -> dict[str, str]:
        """주제의 졸업 채널과 사유를 돌려준다.

        Args:
            topic: 주제 이름.

        Returns:
            channel_id → 사유 사전.
        """
        rows = self._conn.execute(
            "SELECT channel_id, reason FROM topic_graduations WHERE topic = ? ORDER BY channel_id",
            (topic,),
        ).fetchall()
        return {str(r[0]): str(r[1]) for r in rows}

    def mark_drop(self, channel_id: str, topic: str, reason: str, now: str) -> None:
        """순위에서 빠진 사유가 처음 보인 시각을 기록한다(유예 계산용).

        같은 사유가 이어지면 처음 시각을 그대로 두고, 사유가 바뀌면 now 로 바꾼다.

        Args:
            channel_id: 채널 ID.
            topic: 주제 이름.
            reason: 제외 사유(operator_excluded · low_fit · other_topic).
            now: 이번 실행 시각 ISO 8601.
        """
        self._conn.execute(
            "INSERT INTO topic_drop_marks (channel_id, topic, reason, since) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(channel_id, topic) DO UPDATE SET "
            "since = CASE WHEN topic_drop_marks.reason = excluded.reason "
            "THEN topic_drop_marks.since ELSE excluded.since END, "
            "reason = excluded.reason",
            (channel_id, topic, reason, now),
        )
        self._conn.commit()

    def clear_drop(self, channel_id: str, topic: str) -> None:
        """제외 표시(유예 기록)를 지운다.

        Args:
            channel_id: 채널 ID.
            topic: 주제 이름.
        """
        self._conn.execute(
            "DELETE FROM topic_drop_marks WHERE channel_id = ? AND topic = ?",
            (channel_id, topic),
        )
        self._conn.commit()

    def drop_marks_for_topic(self, topic: str) -> dict[str, tuple[str, str]]:
        """주제의 제외 표시를 돌려준다.

        Args:
            topic: 주제 이름.

        Returns:
            channel_id → (사유, 처음 표시 시각) 사전.
        """
        rows = self._conn.execute(
            "SELECT channel_id, reason, since FROM topic_drop_marks WHERE topic = ?",
            (topic,),
        ).fetchall()
        return {str(r[0]): (str(r[1]), str(r[2])) for r in rows}

    def block(self, channel_id: str, reason: str, now: str) -> None:
        """채널을 차단 목록에 넣는다. 이미 있으면 사유 · 시각을 갱신한다.

        Args:
            channel_id: 차단할 채널 ID.
            reason: 차단 사유.
            now: 차단 시각 ISO 8601.
        """
        self._conn.execute(
            "INSERT OR REPLACE INTO blocklist (channel_id, reason, added_at) VALUES (?, ?, ?)",
            (channel_id, reason, now),
        )
        self._conn.commit()

    def is_blocked(self, channel_id: str) -> bool:
        """채널이 차단 목록에 있는지 돌려준다.

        Args:
            channel_id: 채널 ID.

        Returns:
            차단돼 있으면 True.
        """
        row = self._conn.execute(
            "SELECT 1 FROM blocklist WHERE channel_id = ?", (channel_id,)
        ).fetchone()
        return row is not None

    def set_meta(self, key: str, value: str) -> None:
        """메타 값을 넣는다. 같은 키면 덮어쓴다(예: 하루 유닛 사용량).

        Args:
            key: 키.
            value: 값 문자열.
        """
        self._conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, value))
        self._conn.commit()

    def get_meta(self, key: str) -> str | None:
        """메타 값을 돌려준다.

        Args:
            key: 키.

        Returns:
            값, 없으면 None.
        """
        row = self._conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return None if row is None else str(row[0])

    def channel_info(self, channel_id: str) -> dict[str, object] | None:
        """채널 표의 값과 가장 최근 스냅샷의 구독자를 돌려준다.

        Args:
            channel_id: 채널 ID.

        Returns:
            channel_id · title · handle · description · subscribers 사전, 채널이 없으면 None.
        """
        row = self._conn.execute(
            "SELECT title, handle, description FROM channels WHERE channel_id = ?", (channel_id,)
        ).fetchone()
        if row is None:
            return None
        snap = self._conn.execute(
            "SELECT subscribers FROM channel_snapshots WHERE channel_id = ? "
            "ORDER BY taken_at DESC LIMIT 1",
            (channel_id,),
        ).fetchone()
        return {
            "channel_id": channel_id,
            "title": str(row[0]),
            "handle": str(row[1]),
            "description": str(row[2]),
            "subscribers": None if snap is None or snap[0] is None else int(snap[0]),
        }

    def avatar_url(self, channel_id: str) -> str:
        """채널 그림 주소를 돌려준다. 없으면 빈 문자열.

        Args:
            channel_id: 채널 ID.

        Returns:
            저장된 그림 주소, 없으면 "".
        """
        row = self._conn.execute(
            "SELECT avatar_url FROM channels WHERE channel_id = ?", (channel_id,)
        ).fetchone()
        return "" if row is None else str(row[0])

    def latest_channel_snapshot(self, channel_id: str) -> tuple[int | None, int] | None:
        """채널의 가장 최근 스냅샷(구독자 · 총 조회수)을 돌려준다.

        Args:
            channel_id: 채널 ID.

        Returns:
            (구독자 또는 None, 총 조회수) 튜플, 스냅샷이 없으면 None.
        """
        row = self._conn.execute(
            "SELECT subscribers, view_count FROM channel_snapshots WHERE channel_id = ? "
            "ORDER BY taken_at DESC LIMIT 1",
            (channel_id,),
        ).fetchone()
        if row is None:
            return None
        return (None if row[0] is None else int(row[0]), int(row[1]))

    def channel_snapshot_series(
        self, channel_id: str, since: str
    ) -> list[tuple[str, int | None, int]]:
        """since 이후(같은 시각 포함) 채널 스냅샷을 시각 오름차순으로 돌려준다.

        Args:
            channel_id: 채널 ID.
            since: 시작 시각 ISO 8601.

        Returns:
            (taken_at, 구독자 또는 None, 총 조회수) 목록.
        """
        rows = self._conn.execute(
            "SELECT taken_at, subscribers, view_count FROM channel_snapshots "
            "WHERE channel_id = ? AND taken_at >= ? ORDER BY taken_at",
            (channel_id, since),
        ).fetchall()
        return [(str(r[0]), None if r[1] is None else int(r[1]), int(r[2])) for r in rows]

    def video_views_at(self, video_id: str, asof: str) -> int | None:
        """영상의 asof 이하 가장 최근 스냅샷 조회수를 돌려준다.

        Args:
            video_id: 영상 ID.
            asof: 기준 시각 ISO 8601 UTC(…Z).

        Returns:
            조회수, 기준 시각 이전 기록이 없으면 None.
        """
        row = self._conn.execute(
            "SELECT views FROM video_snapshots WHERE video_id = ? AND taken_at <= ? "
            "ORDER BY taken_at DESC LIMIT 1",
            (video_id, asof),
        ).fetchone()
        return None if row is None else int(row[0])

    def latest_video_snapshots(self, channel_id: str) -> list[VideoStats]:
        """채널 영상마다 가장 최근 스냅샷 한 줄씩을 돌려준다.

        Args:
            channel_id: 채널 ID.

        Returns:
            VideoStats 목록(공개일 내림차순).
        """
        rows = self._conn.execute(
            "SELECT v.video_id, v.channel_id, v.title, v.published_at, v.duration_sec, v.views, "
            "v.likes, v.comments, v.is_live, v.was_stream FROM video_snapshots v "
            "WHERE v.channel_id = ? AND v.taken_at = "
            "(SELECT MAX(w.taken_at) FROM video_snapshots w WHERE w.video_id = v.video_id) "
            "ORDER BY v.published_at DESC",
            (channel_id,),
        ).fetchall()
        return [
            VideoStats(
                video_id=str(r[0]),
                channel_id=str(r[1]),
                title=str(r[2]),
                published_at=str(r[3]),
                duration_sec=int(r[4]),
                views=int(r[5]),
                likes=None if r[6] is None else int(r[6]),
                comments=None if r[7] is None else int(r[7]),
                is_live=bool(r[8]),
                was_stream=bool(r[9]),
            )
            for r in rows
        ]

    def latest_snapshot_time(self) -> str | None:
        """채널 스냅샷 가운데 가장 최근 수집 시각. 없으면 None."""
        row = self._conn.execute("SELECT MAX(taken_at) FROM channel_snapshots").fetchone()
        return None if row is None or row[0] is None else str(row[0])

    def recent_video_titles(self, channel_id: str, taken_at: str | None = None) -> list[str]:
        """채널의 영상 스냅샷 제목을 공개일 최신순으로 돌려준다.

        Args:
            channel_id: 채널 ID.
            taken_at: 이 시각 스냅샷만 쓴다. None 이면 가장 최근 스냅샷.

        Returns:
            제목 목록. 스냅샷이 없으면 빈 목록.
        """
        if taken_at is None:
            row = self._conn.execute(
                "SELECT MAX(taken_at) FROM video_snapshots WHERE channel_id = ?", (channel_id,)
            ).fetchone()
            taken_at = None if row is None or row[0] is None else str(row[0])
            if taken_at is None:
                return []
        rows = self._conn.execute(
            "SELECT title FROM video_snapshots WHERE channel_id = ? AND taken_at = ? "
            "ORDER BY published_at DESC",
            (channel_id, taken_at),
        ).fetchall()
        return [str(r[0]) for r in rows]

    def replace_self_tags(self, channel_id: str, tags: list[SelfTag], now: str) -> None:
        """채널의 본인 표현 태그를 새 목록으로 바꾼다.

        운영자가 rejected 로 둔 (attr, value) 는 rejected 를 유지해 되살아나지 않는다.
        새 목록에 없어진 auto 태그는 지운다.

        Args:
            channel_id: 채널 ID.
            tags: 새로 찾은 태그 목록.
            now: 찾은 시각 ISO 8601.
        """
        self._conn.execute(
            "DELETE FROM attr_tags WHERE channel_id = ? AND status = 'auto'", (channel_id,)
        )
        for tag in tags:
            self._conn.execute(
                "INSERT OR IGNORE INTO attr_tags "
                "(channel_id, attr, value, evidence, source_field, found_at, status) "
                "VALUES (?, ?, ?, ?, ?, ?, 'auto')",
                (channel_id, tag.attr, tag.value, tag.evidence, tag.source_field, now),
            )
        self._conn.commit()

    def self_tags(self, channel_id: str, include_rejected: bool = False) -> list[dict[str, str]]:
        """채널의 본인 표현 태그를 돌려준다.

        Args:
            channel_id: 채널 ID.
            include_rejected: True 면 운영자가 거절한 태그도 포함.

        Returns:
            attr · value · evidence · source_field · status 사전 목록(attr, value 순).
        """
        sql = (
            "SELECT attr, value, evidence, source_field, status FROM attr_tags "
            "WHERE channel_id = ? "
        )
        if not include_rejected:
            sql += "AND status = 'auto' "
        sql += "ORDER BY attr, value"
        rows = self._conn.execute(sql, (channel_id,)).fetchall()
        return [
            {
                "attr": str(r[0]),
                "value": str(r[1]),
                "evidence": str(r[2]),
                "source_field": str(r[3]),
                "status": str(r[4]),
            }
            for r in rows
        ]

    def set_tag_status(
        self, channel_id: str, attr: str, value: str, status: str, now: str
    ) -> None:
        """본인 표현 태그의 상태(auto · rejected)를 바꾼다.

        근거 없이 거절만 하는 경우(표에 없던 태그)는 근거 빈 줄로 거절 표시를 남긴다.

        Args:
            channel_id: 채널 ID.
            attr: 속성 이름.
            value: 속성 값.
            status: "auto" 또는 "rejected".
            now: 바꾼 시각 ISO 8601.

        Raises:
            ValueError: status 가 auto · rejected 가 아니거나, 근거 없는 태그를 auto 로 켤 때.
        """
        if status not in _TAG_STATUSES:
            raise ValueError(f"태그 status 는 {_TAG_STATUSES} 중 하나여야 한다: {status}")
        cur = self._conn.execute(
            "UPDATE attr_tags SET status = ?, found_at = ? "
            "WHERE channel_id = ? AND attr = ? AND value = ?",
            (status, now, channel_id, attr, value),
        )
        if cur.rowcount == 0:
            if status == "auto":
                raise ValueError("근거 없는 태그는 auto 로 켤 수 없다")
            self._conn.execute(
                "INSERT INTO attr_tags "
                "(channel_id, attr, value, evidence, source_field, found_at, status) "
                "VALUES (?, ?, ?, '', '', ?, 'rejected')",
                (channel_id, attr, value, now),
            )
        self._conn.commit()

    def set_eligibility(
        self, channel_id: str, episode_key: str, status: str, note: str, now: str
    ) -> None:
        """편 출연 확인 결정을 넣는다. 같은 채널·편이면 덮어쓴다.

        Args:
            channel_id: 채널 ID.
            episode_key: 편 이름(config/episodes.json 키).
            status: "target" 또는 "skip".
            note: 운영자 메모.
            now: 결정 시각 ISO 8601.

        Raises:
            ValueError: status 가 target · skip 이 아닐 때.
        """
        if status not in _ELIGIBILITY_STATUSES:
            raise ValueError(f"출연 확인 status 는 {_ELIGIBILITY_STATUSES} 중 하나여야 한다: {status}")
        self._conn.execute(
            "INSERT OR REPLACE INTO eligibility (channel_id, episode_key, status, note, decided_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (channel_id, episode_key, status, note, now),
        )
        self._conn.commit()

    def clear_eligibility(self, channel_id: str, episode_key: str) -> None:
        """편 출연 확인 결정을 지운다(자동 판단으로 돌아간다).

        Args:
            channel_id: 채널 ID.
            episode_key: 편 이름.
        """
        self._conn.execute(
            "DELETE FROM eligibility WHERE channel_id = ? AND episode_key = ?",
            (channel_id, episode_key),
        )
        self._conn.commit()

    def get_eligibility(self, channel_id: str, episode_key: str) -> dict[str, str] | None:
        """편 출연 확인 결정을 돌려준다.

        Args:
            channel_id: 채널 ID.
            episode_key: 편 이름.

        Returns:
            status · note · decided_at 사전, 결정이 없으면 None.
        """
        row = self._conn.execute(
            "SELECT status, note, decided_at FROM eligibility WHERE channel_id = ? AND episode_key = ?",
            (channel_id, episode_key),
        ).fetchone()
        if row is None:
            return None
        return {
            "channel_id": channel_id,
            "episode_key": episode_key,
            "status": str(row[0]),
            "note": str(row[1]),
            "decided_at": str(row[2]),
        }

    def exclude_from_topic(self, channel_id: str, topic: str, reason: str, now: str) -> None:
        """운영자가 채널을 이 주제에서 뺀다("이 주제 아님"). 같은 채널·주제면 덮어쓴다.

        Args:
            channel_id: 채널 ID.
            topic: 주제 이름(config/topics.json 키).
            reason: 제외 사유(운영자 메모).
            now: 결정 시각 ISO 8601.
        """
        self._conn.execute(
            "INSERT OR REPLACE INTO topic_exclusions (channel_id, topic, reason, decided_at) "
            "VALUES (?, ?, ?, ?)",
            (channel_id, topic, reason, now),
        )
        self._conn.commit()

    def include_in_topic(self, channel_id: str, topic: str) -> None:
        """이 주제 제외 표시를 지운다.

        Args:
            channel_id: 채널 ID.
            topic: 주제 이름.
        """
        self._conn.execute(
            "DELETE FROM topic_exclusions WHERE channel_id = ? AND topic = ?",
            (channel_id, topic),
        )
        self._conn.commit()

    def is_topic_excluded(self, channel_id: str, topic: str) -> bool:
        """채널이 이 주제에서 제외됐는지 돌려준다.

        Args:
            channel_id: 채널 ID.
            topic: 주제 이름.

        Returns:
            제외됐으면 True.
        """
        row = self._conn.execute(
            "SELECT 1 FROM topic_exclusions WHERE channel_id = ? AND topic = ?",
            (channel_id, topic),
        ).fetchone()
        return row is not None

    def purge_older_than(self, cutoff: str) -> dict[str, int]:
        """cutoff 보다 이전(taken_at < cutoff) 의 API 스냅샷을 지운다.

        cutoff 와 같은 시각은 남긴다. metrics 표는 지우지 않는다. last_seen 이
        cutoff 보다 이른 채널은 줄을 남기고 제목 · 소개를 빈 값으로 바꾼다.

        Args:
            cutoff: 기준 시각 ISO 8601 (예: 30일 전).

        Returns:
            표 이름별로 지운 줄 수. 채널 글을 비운 수는 "channel_text" 키로 담는다.
        """
        removed: dict[str, int] = {}
        for table in _PURGE_TABLES:
            cur = self._conn.execute(f"DELETE FROM {table} WHERE taken_at < ?", (cutoff,))
            removed[table] = cur.rowcount
        # 채널 줄은 남기고 API 에서 받은 글(제목 · 소개)만 비운다(30일 규칙).
        cur = self._conn.execute(
            "UPDATE channels SET title = '', description = '' "
            "WHERE last_seen < ? AND (title <> '' OR description <> '')",
            (cutoff,),
        )
        removed["channel_text"] = cur.rowcount
        self._conn.commit()
        return removed

    def record_episode_result(self, episode_key: str, video_id: str, views: int, now: str) -> None:
        """편 성과(영상 조회수)를 한 줄 넣는다(F33).

        같은 편의 30일보다 오래된 줄은 지운다. 최신 1줄은 나이와 상관없이 남긴다.

        Args:
            episode_key: 편 키(episodes.json 의 키).
            video_id: 편 영상 id.
            views: 기록 시점 조회수.
            now: 기록 시각 ISO 8601 (UTC, …Z).
        """
        self._conn.execute(
            "INSERT OR REPLACE INTO episode_results (episode_key, video_id, recorded_at, views) "
            "VALUES (?, ?, ?, ?)",
            (episode_key, video_id, now, views),
        )
        self._conn.execute(
            "DELETE FROM episode_results WHERE episode_key = ? AND recorded_at < ? "
            "AND recorded_at <> (SELECT MAX(recorded_at) FROM episode_results WHERE episode_key = ?)",
            (episode_key, _iso_minus_days(now, PURGE_DAYS), episode_key),
        )
        self._conn.commit()

    def latest_episode_results(self) -> dict[str, tuple[int, str, str]]:
        """편마다 가장 최근 성과를 돌려준다.

        Returns:
            편 키 → (조회수, 기록 시각, 영상 id).
        """
        rows = self._conn.execute(
            "SELECT e.episode_key, e.views, e.recorded_at, e.video_id FROM episode_results e "
            "JOIN (SELECT episode_key, MAX(recorded_at) AS latest FROM episode_results "
            "GROUP BY episode_key) m ON e.episode_key = m.episode_key AND e.recorded_at = m.latest"
        ).fetchall()
        return {str(key): (int(views), str(at), str(vid)) for key, views, at, vid in rows}


def _iso_minus_days(now: str, days: int) -> str:
    """UTC ISO 8601 시각에서 days 일을 뺀 같은 모양 문자열을 돌려준다."""
    moment = datetime.fromisoformat(now) - timedelta(days=days)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _opt_int(value: object) -> int | None:
    """None 이 아니면 정수로 바꾼다."""
    return None if value is None else int(str(value))


def _opt_float(value: object) -> float | None:
    """None 이 아니면 실수로 바꾼다."""
    return None if value is None else float(str(value))


def _as_list(value: object) -> list[object]:
    """리스트면 그대로, 아니면 빈 리스트를 돌려준다."""
    return list(value) if isinstance(value, list) else []
