"""pipeline.episode 테스트 — 편 자료 묶음 · 편 전 팩트체크(diff). 가짜 자료만 쓴다.

실제 API 는 부르지 않는다. YouTubeClient 의 fetch 자리에 FakeYouTube 를 넣는다.
"""

from __future__ import annotations

import pathlib
import urllib.parse
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

import pipeline.episode as episode_mod
from pipeline.api.quota import QuotaBudget
from pipeline.api.youtube import YouTubeApiError, YouTubeClient
from pipeline.episode import build_episode, diff_episodes, main
from pipeline.models import ChannelMetrics, ChannelStats
from pipeline.schema import Episode, EpisodeChannel, VideoRef
from pipeline.store import Store

KEY = "hiking-female"
ASOF = "2026-12-14T00:00:00Z"
NOW = "2026-12-15T00:00:00Z"
BASE = datetime(2026, 12, 15, tzinfo=UTC)
EPISODES: dict[str, Any] = {
    KEY: {
        "topic": "hiking",
        "title": "가짜 편 TOP10",
        "conditions": {"gender": "female"},
        "conditions_text": "가짜 조건",
        "active_days": 90,
    }
}
TOPICS: dict[str, Any] = {"hiking": {"min_fit": 0.0}}
CH_A = "UCfakeAAAAAAAAAAAAAAAAAA"
CH_B = "UCfakeBBBBBBBBBBBBBBBBBB"
CH_C = "UCfakeCCCCCCCCCCCCCCCCCC"
CH_D = "UCfakeDDDDDDDDDDDDDDDDDD"
CH_N = "UCfakeNNNNNNNNNNNNNNNNNN"  # 대상이 아닌 채널: 어떤 호출에도 나오면 안 된다


def _iso(days_ago: int) -> str:
    return (BASE - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


class FakeYouTube:
    """channels · playlistItems · videos 응답을 메모리 자료로 흉내 내는 가짜 fetch."""

    def __init__(self) -> None:
        self.urls: list[str] = []
        self.channels: dict[str, dict[str, Any]] = {}
        self.playlists: dict[str, list[str]] = {}
        self.videos: dict[str, dict[str, Any]] = {}
        self.failing: set[str] = set()

    def __call__(self, url: str) -> dict[str, Any]:
        self.urls.append(url)
        parsed = urllib.parse.urlparse(url)
        endpoint = parsed.path.rsplit("/", 1)[-1]
        q = urllib.parse.parse_qs(parsed.query)
        if endpoint == "channels":
            ids = q["id"][0].split(",")
            return {"items": [self.channels[c] for c in ids if c in self.channels]}
        if endpoint == "playlistItems":
            pid = q["playlistId"][0]
            if pid in self.failing:
                raise YouTubeApiError("YouTube API HTTP 500: Server Error", status=500)
            if pid not in self.playlists:
                raise YouTubeApiError("YouTube API HTTP 404: Not Found", status=404)
            items = self.playlists[pid]
            size = int(q["maxResults"][0])
            start = int(q.get("pageToken", ["0"])[0])
            out: dict[str, Any] = {
                "items": [{"contentDetails": {"videoId": v}} for v in items[start : start + size]]
            }
            if start + size < len(items):
                out["nextPageToken"] = str(start + size)
            return out
        if endpoint == "videos":
            ids = q["id"][0].split(",")
            return {"items": [self.videos[v] for v in ids]}
        raise AssertionError(f"뜻밖의 엔드포인트: {endpoint}")

    def add_channel(
        self,
        cid: str,
        title: str,
        subs: int,
        uploads: list[tuple[str, int, int, int, str]],
        has_long: bool = True,
    ) -> None:
        """채널 하나를 넣는다. uploads 는 (vid, 며칠 전, 길이 초, 조회수, live 표시) 최신순."""
        self.channels[cid] = {
            "id": cid,
            "snippet": {
                "title": title,
                "description": "소개 문장입니다. 문의 test@example.com",
                "publishedAt": "2019-01-01T00:00:00Z",
                "country": "KR",
            },
            "statistics": {
                "subscriberCount": str(subs),
                "viewCount": str(subs * 10),
                "videoCount": str(len(uploads)),
            },
        }
        rows = [(vid, _iso(days), dur, views, live) for vid, days, dur, views, live in uploads]
        self.playlists["UU" + cid[2:]] = [r[0] for r in rows]
        if has_long:
            self.playlists["UULF" + cid[2:]] = [
                r[0] for r in rows if r[2] > 180 and r[4] == "none"
            ]
        for vid, pub, dur, views, live in rows:
            self.videos[vid] = {
                "id": vid,
                "snippet": {
                    "channelId": cid,
                    "title": f"제목 {vid}",
                    "publishedAt": pub,
                    "liveBroadcastContent": live,
                },
                "contentDetails": {"duration": f"PT{dur}S"},
                "statistics": {"viewCount": str(views)},
            }


def _simple(cid: str, views: int, tag: str) -> list[tuple[str, int, int, int, str]]:
    """일반 영상 세 편(같은 조회수)짜리 업로드 목록."""
    return [(f"{tag}{i}", i + 1, 600, views, "none") for i in range(3)]


def _seed(store: Store, fake: FakeYouTube, targets: list[str], others: list[str]) -> None:
    """저장소에 주제 채널을 넣는다. targets 는 운영자가 target 으로 정한 채널."""
    for cid in targets + others:
        info = fake.channels[cid]
        title = str(info["snippet"]["title"])
        store.upsert_channel(cid, title, "", "", "api", ASOF)
        store.link_topic(cid, "hiking", "검색", ASOF)
        store.add_channel_snapshot(
            ChannelStats(cid, title, "", 1000, 0, 0, "2019-01-01T00:00:00Z", "KR"), ASOF
        )
        store.save_metrics(
            ChannelMetrics(channel_id=cid, asof=ASOF, avg_views_recent=1, n_used=1, last_upload_at=ASOF)
        )
        if cid in targets:
            store.set_eligibility(cid, KEY, "target", "", ASOF)


def _client(fake: FakeYouTube) -> YouTubeClient:
    return YouTubeClient("FAKE-KEY-NOT-REAL", QuotaBudget(daily_limit=100_000), fetch=fake)


@pytest.fixture
def store(tmp_path: pathlib.Path) -> Store:
    s = Store(tmp_path / "episode.sqlite")
    yield s
    s.close()


def test_episode_build_uses_only_targets_and_ranks_by_average(store: Store) -> None:
    """대상 채널만 받아 총 조회수 순으로 세운다. 대상 아닌 채널은 어떤 호출에도 나오지 않는다."""
    fake = FakeYouTube()
    fake.add_channel(CH_A, "가짜 가", 100, _simple(CH_A, 1000, "a"))
    fake.add_channel(CH_B, "가짜 나", 100, _simple(CH_B, 3000, "b"))
    fake.add_channel(CH_C, "가짜 다", 100, _simple(CH_C, 2000, "c"))
    fake.add_channel(CH_N, "가짜 비대상", 100, _simple(CH_N, 9000, "n"))
    _seed(store, fake, [CH_A, CH_B, CH_C], [CH_N])

    ep, ctx = build_episode(store, _client(fake), KEY, EPISODES, TOPICS, NOW)

    assert [c.channel_id for c in ep.channels] == [CH_B, CH_C, CH_A]
    assert [c.rank for c in ep.channels] == [1, 2, 3]
    assert ep.reserve == []
    assert all(CH_N not in u for u in fake.urls)
    assert ctx["failed"] == []


def test_episode_build_fills_long_short_top_first_video(store: Store) -> None:
    """일반 · 쇼츠 · 라이브를 나누고 최고 인기 일반 영상 · 가장 이른 공개일을 채운다."""
    fake = FakeYouTube()
    fake.add_channel(
        CH_B,
        "가짜 나",
        100,
        [
            ("b1", 1, 600, 3000, "none"),  # 일반
            ("b2", 2, 30, 9999, "none"),  # 쇼츠(가장 많이 봤지만 일반이 아님)
            ("b3", 3, 0, 700, "upcoming"),  # 예정 라이브 — 뺀다
            ("b4", 10, 900, 2000, "none"),  # 일반
            ("b5", 400, 45, 100, "none"),  # 쇼츠, 가장 오래된 영상
        ],
    )
    fake.add_channel(CH_A, "가짜 가", 100, _simple(CH_A, 1000, "a"))
    _seed(store, fake, [CH_A, CH_B], [])

    ep, _ = build_episode(store, _client(fake), KEY, EPISODES, TOPICS, NOW)
    b = next(c for c in ep.channels if c.channel_id == CH_B)

    assert b.avg_views_recent == 2500
    assert b.n_used == 2
    assert b.recent_video_ids == ["b1", "b4"]
    assert b.long_count == 2
    assert b.short_count == 2
    assert b.top_video == VideoRef("b1", "제목 b1", 3000, _iso(1))
    assert b.first_video_at == _iso(400)
    assert b.last_upload_at == _iso(1)
    assert b.eligible_reason == "operator"


def test_episode_build_without_long_playlist_uses_duration_rule(store: Store) -> None:
    """긴 영상 재생목록이 없으면 180초 기준으로 쇼츠를 가린다."""
    fake = FakeYouTube()
    fake.add_channel(
        CH_C,
        "가짜 다",
        100,
        [("c1", 1, 200, 4000, "none"), ("c2", 2, 170, 100, "none")],
        has_long=False,
    )
    fake.add_channel(CH_A, "가짜 가", 100, _simple(CH_A, 1000, "a"))
    _seed(store, fake, [CH_A, CH_C], [])

    ep, _ = build_episode(store, _client(fake), KEY, EPISODES, TOPICS, NOW)
    c = next(x for x in ep.channels if x.channel_id == CH_C)
    assert (c.long_count, c.short_count) == (1, 1)
    assert c.top_video is not None and c.top_video.video_id == "c1"


def test_episode_build_failed_channel_is_dropped_and_reported(store: Store) -> None:
    """영상 목록을 못 받은 채널은 빼고 context 의 failed 에 적는다."""
    fake = FakeYouTube()
    fake.add_channel(CH_A, "가짜 가", 100, _simple(CH_A, 1000, "a"))
    fake.add_channel(CH_B, "가짜 나", 100, _simple(CH_B, 3000, "b"))
    fake.add_channel(CH_C, "가짜 다", 100, _simple(CH_C, 2000, "c"))
    fake.failing.add("UULF" + CH_C[2:])
    _seed(store, fake, [CH_A, CH_B, CH_C], [])

    ep, ctx = build_episode(store, _client(fake), KEY, EPISODES, TOPICS, NOW)
    assert [c.channel_id for c in ep.channels] == [CH_B, CH_A]
    assert ctx["failed"] == [CH_C]


def test_episode_build_splits_top_and_reserve(store: Store) -> None:
    """앞 top_n 은 channels, 다음 reserve_n 은 reserve 로 나누고 순위는 이어진다."""
    fake = FakeYouTube()
    fake.add_channel(CH_A, "가짜 가", 100, _simple(CH_A, 1000, "a"))
    fake.add_channel(CH_B, "가짜 나", 100, _simple(CH_B, 3000, "b"))
    fake.add_channel(CH_C, "가짜 다", 100, _simple(CH_C, 2000, "c"))
    fake.add_channel(CH_D, "가짜 라", 100, _simple(CH_D, 500, "d"))
    _seed(store, fake, [CH_A, CH_B, CH_C, CH_D], [])

    ep, _ = build_episode(store, _client(fake), KEY, EPISODES, TOPICS, NOW, top_n=2, reserve_n=5)
    assert [c.channel_id for c in ep.channels] == [CH_B, CH_C]
    assert [c.channel_id for c in ep.reserve] == [CH_A, CH_D]
    assert [c.rank for c in ep.reserve] == [3, 4]


def test_episode_build_truncates_big_upload_list(store: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    """업로드 상한에 닿은 채널은 truncated 로 표시한다."""
    monkeypatch.setattr(episode_mod, "UPLOAD_CAP", 3)
    fake = FakeYouTube()
    many = [(f"x{i}", i + 1, 600, 1000, "none") for i in range(5)]
    fake.add_channel(CH_B, "가짜 나", 100, many)
    fake.add_channel(CH_A, "가짜 가", 100, _simple(CH_A, 500, "a"))
    _seed(store, fake, [CH_A, CH_B], [])

    _, ctx = build_episode(store, _client(fake), KEY, EPISODES, TOPICS, NOW)
    assert ctx["truncated"] == [CH_B]


def test_episode_build_blocks_contact_in_public_data(store: Store) -> None:
    """공개 자료에 연락처가 남으면(check_public) ValueError 로 막는다."""
    fake = FakeYouTube()
    fake.add_channel(CH_A, "문의 owner@example.com", 100, _simple(CH_A, 1000, "a"))
    _seed(store, fake, [CH_A], [])

    with pytest.raises(ValueError):
        build_episode(store, _client(fake), KEY, EPISODES, TOPICS, NOW)


def test_episode_build_without_targets_raises(store: Store) -> None:
    """대상 채널이 하나도 없으면 빈 편을 만들지 않고 ValueError."""
    fake = FakeYouTube()
    fake.add_channel(CH_N, "가짜 비대상", 100, _simple(CH_N, 9000, "n"))
    _seed(store, fake, [], [CH_N])

    with pytest.raises(ValueError):
        build_episode(store, _client(fake), KEY, EPISODES, TOPICS, NOW)


def test_episode_build_context_keeps_description_without_contacts(store: Store) -> None:
    """비공개 context 의 소개 글에는 연락처가 남지 않는다."""
    fake = FakeYouTube()
    fake.add_channel(CH_A, "가짜 가", 100, _simple(CH_A, 1000, "a"))
    _seed(store, fake, [CH_A], [])

    _, ctx = build_episode(store, _client(fake), KEY, EPISODES, TOPICS, NOW)
    desc = ctx["channels"][0]["description"]
    assert "test@example.com" not in desc
    assert ctx["channels"][0]["recent_titles"][0] == "제목 a0"


def test_episode_build_criteria_text_from_config(store: Store) -> None:
    """criteria 는 편 설정의 conditions_text 를 쓰고 집계 출처를 밝힌다."""
    fake = FakeYouTube()
    fake.add_channel(CH_A, "가짜 가", 100, _simple(CH_A, 1000, "a"))
    _seed(store, fake, [CH_A], [])

    ep, _ = build_episode(store, _client(fake), KEY, EPISODES, TOPICS, NOW)
    assert ep.criteria["conditions"] == "가짜 조건"
    assert "공식 순위 아님" in ep.criteria["source_note"]
    assert ep.asof == NOW


def _ch(rank: int, cid: str, avg: int, subs: int, last: str) -> EpisodeChannel:
    return EpisodeChannel(
        rank=rank,
        channel_id=cid,
        title=f"가짜 {cid[-1]}",
        handle="",
        url="",
        subscribers=subs,
        total_views=0,
        video_count=0,
        long_count=0,
        short_count=0,
        avg_views_recent=avg,
        total_views_recent=avg,  # 테스트 자료: 합계는 평균과 같은 값으로 둔다
        n_used=1,
        recent_video_ids=["v"],
        efficiency=None,
        upload_interval_days=None,
        top_video=None,
        first_video_at="",
        channel_created_at="",
        last_upload_at=last,
        eligible_reason="operator",
    )


def _episode(channels: list[EpisodeChannel], reserve: list[EpisodeChannel] | None = None) -> Episode:
    return Episode(
        schema="episode/1",
        key=KEY,
        title="가짜",
        asof=NOW,
        criteria={},
        channels=channels,
        reserve=reserve or [],
    )


def test_episode_diff_same_episode_is_empty() -> None:
    """같은 자료끼리 비교하면 줄이 없다."""
    ep = _episode([_ch(1, CH_A, 1000, 100, _iso(1))])
    assert diff_episodes(ep, ep) == []


def test_episode_diff_reports_rank_avg_subs_new_gone_and_inactive() -> None:
    """순위 · 평균 ±5% · 구독자 · 새로 · 빠짐 · 90일 넘은 활동 중단을 한국어 줄로 낸다."""
    old = _episode(
        [
            _ch(1, CH_A, 1000, 100, _iso(1)),
            _ch(2, CH_B, 900, 90, _iso(1)),
            _ch(3, CH_C, 800, 80, _iso(1)),
        ]
    )
    new = _episode(
        [
            _ch(1, CH_B, 1100, 120, _iso(1)),
            _ch(2, CH_A, 1000, 100, _iso(1)),
            _ch(3, CH_D, 700, 70, "2025-01-01T00:00:00Z"),
        ]
    )
    lines = diff_episodes(old, new)
    text = "\n".join(lines)

    assert any("순위 변동" in x and "가짜 B" in x and "2위 → 1위" in x for x in lines)
    assert any("총 조회수" in x and "가짜 B" in x and "+22" in x for x in lines)
    assert any("구독자 변화" in x and "가짜 B" in x for x in lines)
    assert any("새로 들어온 채널" in x and "가짜 D" in x for x in lines)
    assert any("빠진 채널" in x and "가짜 C" in x for x in lines)
    assert any("활동 중단 의심" in x and "가짜 D" in x for x in lines)
    assert "가짜 A" in text  # 순위만 바뀐 A 는 변동 줄에 나온다
    assert not any("총 조회수" in x and "가짜 A" in x for x in lines)


def test_episode_main_unknown_episode_returns_error(capsys: pytest.CaptureFixture[str]) -> None:
    """없는 편 이름이면 API 를 부르지 않고 1을 돌려준다."""
    assert main(["build", "--episode", "no-such-episode"]) == 1
    assert "없는 편" in capsys.readouterr().out



def test_episode_build_min_topic_long_videos_filters_channels(store: Store) -> None:
    """편 조건 min_topic_long_videos: 올해 등산 긴 영상이 기준보다 적은 채널은 편에서 빠진다."""
    episodes = {KEY: dict(EPISODES[KEY], conditions={}, min_topic_long_videos=2)}
    topics = {"hiking": {"min_fit": 0.0, "keywords": ["등산"], "compete_keywords": ["캠핑"]}}
    fake = FakeYouTube()
    # 가: 올해 등산 긴 영상 3편 → 남는다
    fake.add_channel(CH_A, "가짜 가", 100, [(f"a등산{i}", i + 1, 600, 1000, "none") for i in range(3)])
    # 나: 평균은 더 높지만 등산 영상이 쇼츠 · 캠핑뿐 → 빠진다
    fake.add_channel(
        CH_B,
        "가짜 나",
        100,
        [("b등산0", 1, 30, 5000, "none"), ("b등산캠핑1", 2, 600, 5000, "none"), ("b2", 3, 600, 5000, "none")],
    )
    _seed(store, fake, [CH_A, CH_B], [])

    ep, _ = build_episode(store, _client(fake), KEY, episodes, topics, NOW)

    assert [c.channel_id for c in ep.channels] == [CH_A]


def test_episode_build_drops_channel_that_turns_ineligible_after_refresh(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    """새 지표를 받은 뒤 대상에서 빠진 채널(예: 적합도 미달)은 편에 넣지 않는다."""
    fake = FakeYouTube()
    fake.add_channel(CH_A, "가짜 가", 100, _simple(CH_A, 1000, "a"))
    fake.add_channel(CH_B, "가짜 나", 100, _simple(CH_B, 3000, "b"))
    fake.add_channel(CH_C, "가짜 다", 100, _simple(CH_C, 2000, "c"))
    _seed(store, fake, [CH_A, CH_B, CH_C], [])
    calls = {"n": 0}

    def fake_eligible(*_args: object, **_kwargs: object) -> list[str]:
        calls["n"] += 1
        return [CH_A, CH_B, CH_C] if calls["n"] == 1 else [CH_A, CH_C]

    monkeypatch.setattr("pipeline.episode.eligible_channels", fake_eligible)
    monkeypatch.setattr("pipeline.publish_check.eligible_channels", fake_eligible)

    ep, _ = build_episode(store, _client(fake), KEY, EPISODES, TOPICS, NOW)

    assert [c.channel_id for c in ep.channels] == [CH_C, CH_A]
