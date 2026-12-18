"""pipeline.export_site 테스트 — 사이트 JSON 만들기 · 공개 전 검사 · 원자적 쓰기.

가짜 자료만 쓴다(가짜 채널 ID · 가짜 이름). 네트워크 호출은 없다.
"""

from __future__ import annotations

import copy
import json
import pathlib
import sqlite3
from typing import Any

import pytest

from pipeline.api.youtube import _channel_stats
from pipeline.attributes import SelfTag
from pipeline.export_site import build_site, load_bundles, load_intros, main, publish_site
from pipeline.models import ChannelMetrics, ChannelStats, VideoStats
from pipeline.publish_check import check_site
from pipeline.schema import EPISODE_SCHEMA, Episode, EpisodeChannel
from pipeline.schema_io import episode_to_dict
from pipeline.site_schema import NEVER_PUBLIC_KEYS, RANKING_ONLY_KEYS
from pipeline.store import Store

NOW = "2026-12-15T06:30:00Z"
YESTERDAY = "2026-12-14T06:30:00Z"
EMAIL = "fakeperson@example.com"
EP = "hiking-female"

A = "UCfakeAAAAAAAAAAAAAAAAAA"
B = "UCfakeBBBBBBBBBBBBBBBBBB"
C = "UCfakeCCCCCCCCCCCCCCCCCC"  # 주제 안, 편 대상 아님 (D30)
D = "UCfakeDDDDDDDDDDDDDDDDDD"  # 차단
E = "UCfakeEEEEEEEEEEEEEEEEEE"  # 주제 적합도 미달
F = "UCfakeFFFFFFFFFFFFFFFFFF"  # 지난 날짜 지표
G = "UCfakeGGGGGGGGGGGGGGGGGG"  # 예비 채널

TOPIC_CFG: dict[str, Any] = {"hiking": {"keywords": ["등산"], "suffix_keywords": None, "min_fit": 0.2}}
CATALOG: dict[str, Any] = {
    "fields": [{"key": "outdoor", "label": "아웃도어"}],
    "topics": [
        {"key": "hiking", "label": "등산", "field": "outdoor", "bg": "/topic-bg/hiking.jpg",
         "status": "active"},
        {"key": "camping", "label": "캠핑", "field": "outdoor", "bg": "/topic-bg/camping.jpg",
         "status": "planned"},
    ],
}
EPISODES: dict[str, Any] = {
    EP: {"topic": "hiking", "title": "가짜 편 TOP10", "conditions_text": "가짜 조건",
         "active_days": 90},
    "no-bundle": {"topic": "hiking", "title": "없는 편", "conditions_text": "가짜", "active_days": 90},
}


def _add_channel(
    store: Store,
    cid: str,
    title: str,
    *,
    desc: str = "",
    avatar: str = "",
    avg: int | None = None,
    asof: str = NOW,
    titles: tuple[str, ...] = ("등산 브이로그", "산행 기록"),
    female: bool = False,
) -> None:
    """가짜 채널 한 개를 저장소에 넣는다(채널 · 스냅샷 · 영상 · 지표 · 주제 연결)."""
    store.upsert_channel(cid, title, "@fake" + cid[-4:], desc, "api", NOW, avatar_url=avatar)
    store.add_channel_snapshot(
        ChannelStats(cid, title, desc, 1000, 50000, 40, "2020-01-01T00:00:00Z", "",
                     thumbnail_url=avatar),
        NOW,
    )
    videos = [
        VideoStats(
            video_id=f"{cid[-6:]}v{i}", channel_id=cid, title=t,
            published_at=f"2026-12-{10 - i:02d}T00:00:00Z", duration_sec=600,
            views=1000 * (i + 1), likes=1, comments=0, is_live=False,
        )
        for i, t in enumerate(titles)
    ]
    store.add_video_snapshots(videos, NOW)
    store.link_topic(cid, "hiking", "검색", NOW)
    if avg is not None:
        store.save_metrics(
            ChannelMetrics(
                channel_id=cid, asof=asof, avg_views_recent=avg, total_views_recent=avg, n_used=1,
                video_ids=[videos[0].video_id], upload_interval_days=7.0,
                top_video_id=videos[0].video_id, top_video_views=videos[0].views,
                last_upload_at="2026-12-10T00:00:00Z", long_count=3, short_count=1,
            )
        )
    if female:
        store.replace_self_tags(cid, [SelfTag("gender", "female", "가짜 근거 여자", "channel_title")], NOW)


def _bundle_channel(cid: str, rank: int, title: str, avg: int) -> EpisodeChannel:
    """가짜 편 자료 채널 한 줄."""
    return EpisodeChannel(
        rank=rank, channel_id=cid, title=title, handle="", url="https://www.youtube.com/channel/" + cid,
        subscribers=1000, total_views=50000, video_count=40, long_count=3, short_count=1,
        avg_views_recent=avg, total_views_recent=avg, n_used=1, recent_video_ids=["x"], efficiency=None,
        upload_interval_days=7.0, top_video=None, first_video_at="2026-01-01T00:00:00Z",
        channel_created_at="2020-01-01T00:00:00Z", last_upload_at="2026-12-10T00:00:00Z",
        eligible_reason="self_tag",
    )


@pytest.fixture
def world(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> Store:
    """가짜 저장소 · 편 자료 묶음을 만든다. YTS_CACHE_DIR 을 tmp 로 돌린다."""
    monkeypatch.setenv("YTS_CACHE_DIR", str(tmp_path))
    store = Store(tmp_path / "db.sqlite")
    _add_channel(store, A, "가짜 등산 A", desc="문의 " + EMAIL + "\n등산 소개 둘째 줄",
                 avatar="https://example.invalid/a.jpg", avg=5000, female=True)
    _add_channel(store, B, "가짜 등산 B", avg=4000, female=True)
    _add_channel(store, C, "가짜 등산 C", avg=3000)
    _add_channel(store, G, "가짜 등산 G", avg=3500, female=True)
    _add_channel(store, D, "가짜 등산 D", avg=6000, female=True)
    store.block(D, "테스트 차단", NOW)
    _add_channel(store, E, "가짜 등산 E", avg=2000, titles=("브이로그 일상",))
    _add_channel(store, F, "가짜 등산 F", avg=1500, asof=YESTERDAY)
    ep = Episode(
        schema=EPISODE_SCHEMA, key=EP, title="가짜 편 TOP10", asof=NOW,
        criteria={"metric": "m", "exclude": "e", "conditions": "c", "source_note": "s"},
        channels=[_bundle_channel(A, 1, "가짜 등산 A", 5000), _bundle_channel(B, 2, "가짜 등산 B", 4000)],
        reserve=[_bundle_channel(G, 3, "가짜 등산 G", 3500), _bundle_channel(D, 4, "가짜 등산 D", 6000)],
    )
    folder = tmp_path / "episodes" / EP
    folder.mkdir(parents=True)
    (folder / "episode.json").write_text(json.dumps(episode_to_dict(ep), ensure_ascii=False), "utf-8")
    return store


def _build(
    store: Store, ranking_public: bool = False, intros: dict[str, dict[str, str]] | None = None
) -> tuple[dict[str, Any], dict[str, set[str]]]:
    """저장소 · 편 자료 묶음으로 사이트 자료를 만든다."""
    bundles, _missing = load_bundles(pathlib.Path(_cache()) / "episodes", EPISODES)
    return build_site(
        store, episodes=EPISODES, topics=TOPIC_CFG, catalog=CATALOG,
        ranking_public=ranking_public, bundles=bundles, now=NOW, intros=intros,
    )


def _cache() -> str:
    """테스트용 자료 폴더(YTS_CACHE_DIR)."""
    import os

    return os.environ["YTS_CACHE_DIR"]


def _all_keys(node: Any) -> set[str]:
    """중첩 자료의 모든 키를 모은다."""
    keys: set[str] = set()
    if isinstance(node, dict):
        for key, value in node.items():
            keys.add(str(key))
            keys |= _all_keys(value)
    elif isinstance(node, list):
        for value in node:
            keys |= _all_keys(value)
    return keys


def test_export_site_before_mode_has_no_ranking_keys(world: Store) -> None:
    """수락 전에는 순위 · 평균 · 계산 키가 어떤 파일에도 없고, 검사도 통과한다."""
    files, allowed = _build(world, ranking_public=False)
    for path, data in files.items():
        assert not (_all_keys(data) & RANKING_ONLY_KEYS), path
    assert check_site(files, world, allowed, ranking_public=False) == []


def test_export_site_after_mode_has_rank_sorted_by_rank(world: Store) -> None:
    """수락 뒤에는 주제 채널이 순위순이고, 편 채널에 rank · 평균이 붙는다."""
    files, _ = _build(world, ranking_public=True)
    topic = files["topics/hiking.json"]["channels"]
    assert [c["channel_id"] for c in topic] == [A, B, G, C]
    assert [c["rank"] for c in topic] == [1, 2, 3, 4]
    episode = files[f"episodes/{EP}.json"]
    assert [c["rank"] for c in episode["channels"]] == [1, 2]
    assert episode["channels"][0]["avg_views_recent"] == 5000
    assert "close_call_with" in episode["channels"][0]


def test_export_site_blocked_channel_excluded(world: Store) -> None:
    """차단된 채널은 주제 · 편 · 채널 파일 어디에도 나오지 않는다."""
    files, allowed = _build(world, ranking_public=True)
    assert D not in json.dumps(files, ensure_ascii=False)
    assert D not in allowed["topics/hiking.json"]
    assert D not in allowed[f"episodes/{EP}.json"]


def test_export_site_low_fit_and_stale_excluded_from_topic(world: Store) -> None:
    """적합도 미달(E) · 지난 날짜 지표(F)는 주제 채널 목록에서 빠진다."""
    files, allowed = _build(world)
    assert E not in allowed["topics/hiking.json"]
    assert F not in allowed["topics/hiking.json"]
    assert E not in json.dumps(files, ensure_ascii=False)
    assert F not in json.dumps(files, ensure_ascii=False)


def test_export_site_purged_title_excluded_from_topic(world: Store) -> None:
    """30일 넘게 갱신 안 돼 이름 · 소개가 지워진 채널(C)은 주제 목록에 빈 이름으로 나오지 않는다(API 정책, T8-8)."""
    world._conn.execute("UPDATE channels SET title = '', description = '' WHERE channel_id = ?", (C,))
    files, allowed = _build(world)
    assert C not in allowed["topics/hiking.json"]
    assert all(c["title"] for c in files["topics/hiking.json"]["channels"])


def test_export_site_topic_allows_non_target_but_episode_rejects(world: Store) -> None:
    """주제 안 채널(C)은 주제 파일에 허용되고, 편 파일에는 허용되지 않는다(D30)."""
    files, allowed = _build(world)
    assert C in allowed["topics/hiking.json"]
    assert C not in allowed[f"episodes/{EP}.json"]
    assert check_site(files, world, allowed, ranking_public=False) == []
    injected = copy.deepcopy(files)
    injected[f"episodes/{EP}.json"]["channels"].append({"channel_id": C, "title": "x"})
    problems = check_site(injected, world, allowed, ranking_public=False)
    assert any(C in p for p in problems)


def test_export_site_never_emits_eligible_reason(world: Store) -> None:
    """편 자료 묶음의 eligible_reason · status 등 비공개 키는 나오지 않는다."""
    files, _ = _build(world, ranking_public=True)
    assert "eligible_reason" not in json.dumps(files)
    for path, data in files.items():
        if path == "site.json":
            continue
        assert not (_all_keys(data) & NEVER_PUBLIC_KEYS), path


def test_export_site_strips_contacts_in_blurb_and_description(world: Store) -> None:
    """소개 첫 줄(blurb)과 채널 설명(description)에서 이메일이 지워진다."""
    files, _ = _build(world)
    channel_a = files[f"channels/{A}.json"]
    assert EMAIL not in channel_a["description"]
    assert EMAIL not in json.dumps(files, ensure_ascii=False)
    topic_a = next(c for c in files["topics/hiking.json"]["channels"] if c["channel_id"] == A)
    assert len(topic_a["blurb"]) <= 80
    assert topic_a["avatar_url"] == "https://example.invalid/a.jpg"


def test_export_site_check_site_flags_each_problem(world: Store) -> None:
    """검사는 허용 밖 채널 · 공개 안 된 속성 · 연락처 · AI 표시 · 비공개 키 · 수락 전 순위 키를 잡는다."""
    files, allowed = _build(world)
    cases: dict[str, Any] = {
        "not_allowed": lambda f: f["topics/hiking.json"]["channels"].append({"channel_id": E}),
        "attribute": lambda f: f[f"channels/{A}.json"].update(
            attributes=[{"attr": "gender", "value": "male", "label": "남", "evidence": "x"}]
        ),
        "contact": lambda f: f[f"channels/{A}.json"].update(description="문의 " + EMAIL),
        "inferred": lambda f: f[f"channels/{A}.json"].update(inferred=True),
        "source_ai": lambda f: f[f"channels/{A}.json"].update(source="ai"),
        "never_public": lambda f: f[f"channels/{A}.json"].update(eligible_reason="self_tag"),
        "ranking_key": lambda f: f[f"channels/{A}.json"].update(rank=1),
    }
    for name, mutate in cases.items():
        broken = copy.deepcopy(files)
        mutate(broken)
        problems = check_site(broken, world, allowed, ranking_public=False)
        assert problems, name
        assert all(EMAIL not in p for p in problems), name


def test_export_site_avatar_column_added_on_old_db(tmp_path: pathlib.Path) -> None:
    """avatar_url 열이 없는 옛 DB 를 열면 열이 생기고, 빈 값은 기존 그림을 지우지 않는다."""
    path = tmp_path / "old.sqlite"
    conn = sqlite3.connect(str(path))
    conn.execute(
        "CREATE TABLE channels (channel_id TEXT PRIMARY KEY, title TEXT NOT NULL, handle TEXT NOT NULL, "
        "description TEXT NOT NULL, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, source TEXT NOT NULL)"
    )
    conn.execute(
        "INSERT INTO channels VALUES (?, '가짜', '', '', ?, ?, 'api')", (A, NOW, NOW)
    )
    conn.commit()
    conn.close()

    with Store(path) as store:
        cols = {str(r[1]) for r in store._conn.execute("PRAGMA table_info(channels)")}
        assert "avatar_url" in cols
        assert store.avatar_url(A) == ""
        store.upsert_channel(A, "가짜", "", "", "api", NOW, avatar_url="https://example.invalid/a.jpg")
        store.upsert_channel(A, "가짜", "", "", "api", NOW, avatar_url="")
        assert store.avatar_url(A) == "https://example.invalid/a.jpg"


def test_export_site_channel_stats_reads_thumbnail() -> None:
    """channels.list 응답에서 medium → default 순으로 그림 주소를 읽는다."""
    medium = {"id": A, "snippet": {"title": "가짜", "thumbnails": {
        "medium": {"url": "https://example.invalid/m.jpg"}, "default": {"url": "https://example.invalid/d.jpg"}}}}
    default_only = {"id": B, "snippet": {"title": "가짜", "thumbnails": {
        "default": {"url": "https://example.invalid/d.jpg"}}}}
    none = {"id": C, "snippet": {"title": "가짜"}}
    assert _channel_stats(medium).thumbnail_url == "https://example.invalid/m.jpg"
    assert _channel_stats(default_only).thumbnail_url == "https://example.invalid/d.jpg"
    assert _channel_stats(none).thumbnail_url == ""


def test_export_site_failed_check_writes_nothing(world: Store, tmp_path: pathlib.Path) -> None:
    """검사에 걸리면 아무것도 쓰지 않고, 이전 출력은 그대로 남는다."""
    files, allowed = _build(world)
    out = tmp_path / "site"
    out.mkdir()
    (out / "keep.txt").write_text("old", "utf-8")
    broken = copy.deepcopy(files)
    broken[f"channels/{A}.json"]["description"] = "문의 " + EMAIL
    problems = publish_site(broken, world, allowed, False, out)
    assert problems
    assert (out / "keep.txt").read_text("utf-8") == "old"
    assert not (out / "site.json").exists()

    problems = publish_site(files, world, allowed, False, out)
    assert problems == []
    assert (out / "site.json").exists()
    assert not (out / "keep.txt").exists()


def test_export_site_index_status_and_missing_bundle(world: Store) -> None:
    """site.json: 채널이 있는 주제만 active, 자료 묶음이 없는 편은 빠진다."""
    files, _ = _build(world)
    index = files["site.json"]
    hiking = next(t for t in index["topics"] if t["key"] == "hiking")
    camping = next(t for t in index["topics"] if t["key"] == "camping")
    assert hiking["status"] == "active" and hiking["channel_count"] == 4
    assert camping["status"] == "planned" and camping["channel_count"] == 0 and camping["asof"] is None
    assert [e["key"] for e in index["episodes"]] == [EP]
    assert index["ranking_public"] is False


def test_export_site_series_last_30_days_per_day(world: Store) -> None:
    """series 는 최근 30일 안의 날짜별 마지막 스냅샷을 날짜 오름차순으로 담는다."""
    world.add_channel_snapshot(ChannelStats(A, "가짜", "", 900, 40000, 40, "2020-01-01T00:00:00Z", ""),
                               "2026-12-10T06:30:00Z")
    world.add_channel_snapshot(ChannelStats(A, "가짜", "", 800, 30000, 40, "2020-01-01T00:00:00Z", ""),
                               "2026-11-01T06:30:00Z")
    files, _ = _build(world)
    dates = [p["date"] for p in files[f"channels/{A}.json"]["series"]]
    assert dates == ["2026-12-10", "2026-12-15"]


def test_export_site_main_missing_db_returns_2(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """저장소 파일이 없으면 종료 코드 2 로 끝나고 아무것도 만들지 않는다."""
    monkeypatch.setenv("YTS_CACHE_DIR", str(tmp_path))
    assert main(["--dry-run"]) == 2
    assert not (tmp_path / "site").exists()


def test_export_site_first_video_only_from_full_upload_list(world: Store) -> None:
    """첫 영상 날짜는 편 자료(업로드 전체)에서만 — 최근 스냅샷만 있는 채널은 null(신생 오판 방지)."""
    files, _ = _build(world)
    topic = {c["channel_id"]: c for c in files["topics/hiking.json"]["channels"]}
    assert topic[A]["first_video_at"] == "2026-01-01T00:00:00Z"
    assert topic[C]["first_video_at"] is None
    assert files[f"channels/{A}.json"]["first_video_at"] == "2026-01-01T00:00:00Z"
    assert files[f"channels/{C}.json"]["first_video_at"] is None
    episode = files[f"episodes/{EP}.json"]
    assert all(c["first_video_at"] == "2026-01-01T00:00:00Z" for c in episode["channels"])


INTRO_A = (
    "산행 기록을 차분하게 올리는 채널입니다. "
    "처음 걷는 분들도 따라 하기 좋은 코스를 자세히 소개하고, 걷기 전 준비물과 날씨 확인 방법, 초보자가 챙기면 좋은 간단한 장비 목록도 함께 알려 줍니다. "
    "영상마다 걷는 길의 흐름을 천천히 보여 주어 화면만 봐도 산행 분위기를 짐작할 수 있고, 걷는 속도와 쉬는 지점도 함께 보입니다. "
    "산 아래 마을의 식당 이야기와 긴 산행을 마친 뒤 쉬어 가기 좋은 장소도 종종 정리해 두어 다음 걸음을 차근차근 준비하는 데 실질적인 도움이 됩니다. "
    "계절마다 달라지는 길의 모습도 차분한 설명과 함께 담아 두어 같은 코스를 여러 계절에 걸쳐 살펴볼 수 있습니다."
)


def _write_episode_material(folder: pathlib.Path, script_cards: list[dict[str, Any]] | None) -> None:
    """가짜 편 자료(script.json · context.json)를 쓴다. script_cards 가 None 이면 script.json 을 안 쓴다."""
    context = {
        "channels": [
            {"channel_id": A, "description": "산행 기록을 올립니다.", "recent_titles": ["가짜 코스 안내"]},
            {"channel_id": B, "description": "등산 글입니다.", "recent_titles": ["가짜 산행 일지"]},
        ],
        "reserve": [],
    }
    (folder / "context.json").write_text(json.dumps(context, ensure_ascii=False), "utf-8")
    if script_cards is None:
        return
    script = {
        "schema": "script/1",
        "episode_key": EP,
        "asof": NOW,
        "intro": "가짜 도입",
        "cards": script_cards,
        "outro": "가짜 마무리",
    }
    (folder / "script.json").write_text(json.dumps(script, ensure_ascii=False), "utf-8")


def _card_dict(cid: str, rank: int, body: str) -> dict[str, Any]:
    return {
        "channel_id": cid,
        "rank": rank,
        "features": ["가짜특징", "테스트태그", "예시표현"],
        "body": body,
        "numbers": "",
        "recommend": "산 길을 천천히 걷고 싶다면 보기 좋습니다.",
    }


def test_export_site_intro_only_for_cards_passing_gate(world: Store, tmp_path: pathlib.Path) -> None:
    """검사 게이트를 통과한 카드의 body 만 intro 로 싣는다. 금지 낱말이 든 카드는 빼고, 나머지는 그대로."""
    folder = tmp_path / "episodes" / EP
    _write_episode_material(folder, [
        _card_dict(A, 1, INTRO_A),
        _card_dict(B, 2, "외모가 돋보이는 채널입니다. 산행 기록을 차분하게 올립니다."),
    ])
    bundles, _ = load_bundles(tmp_path / "episodes", EPISODES)
    intros = load_intros(tmp_path / "episodes", bundles)
    assert intros[EP] == {A: INTRO_A}

    files, _ = _build(world, intros=intros)
    entry_a = next(e for e in files[f"channels/{A}.json"]["episodes"] if e["key"] == EP)
    entry_b = next(e for e in files[f"channels/{B}.json"]["episodes"] if e["key"] == EP)
    assert entry_a["intro"] == INTRO_A
    assert "intro" not in entry_b


def test_export_site_intro_absent_without_script(world: Store, tmp_path: pathlib.Path) -> None:
    """script.json 이 없는 편은 intro 키 자체가 없다."""
    _write_episode_material(tmp_path / "episodes" / EP, None)
    bundles, _ = load_bundles(tmp_path / "episodes", EPISODES)
    intros = load_intros(tmp_path / "episodes", bundles)
    files, _ = _build(world, intros=intros)
    entry_a = next(e for e in files[f"channels/{A}.json"]["episodes"] if e["key"] == EP)
    assert "intro" not in entry_a
    assert "key" in entry_a and "title" in entry_a


def test_export_site_intro_strips_contacts(world: Store, tmp_path: pathlib.Path) -> None:
    """intro 에 든 이메일은 공개 전에 지운다."""
    folder = tmp_path / "episodes" / EP
    _write_episode_material(folder, [_card_dict(A, 1, INTRO_A + " 문의 " + EMAIL)])
    bundles, _ = load_bundles(tmp_path / "episodes", EPISODES)
    intros = load_intros(tmp_path / "episodes", bundles)
    assert EMAIL not in intros[EP][A]


def test_export_site_each_episode_target_uses_own_conditions(world: Store, tmp_path: pathlib.Path) -> None:
    """각 편의 criteria.target 은 그 편의 conditions_text 를 쓴다(마지막 편 설정이 섞이지 않는다)."""
    ep2 = "fake-episode-two"
    folder2 = tmp_path / "episodes" / ep2
    folder2.mkdir(parents=True)
    src = (tmp_path / "episodes" / EP / "episode.json").read_text(encoding="utf-8")
    (folder2 / "episode.json").write_text(src.replace(f'"{EP}"', f'"{ep2}"'), encoding="utf-8")
    episodes: dict[str, Any] = {
        EP: {"topic": "hiking", "title": "가짜 편 하나", "conditions_text": "가짜 조건 하나", "active_days": 90},
        ep2: {"topic": "hiking", "title": "가짜 편 둘", "conditions_text": "가짜 조건 둘", "active_days": 90},
    }
    bundles, _missing = load_bundles(pathlib.Path(_cache()) / "episodes", episodes)
    files, _allowed = build_site(
        world, episodes=episodes, topics=TOPIC_CFG, catalog=CATALOG,
        ranking_public=False, bundles=bundles, now=NOW, intros=None,
    )
    assert files[f"episodes/{EP}.json"]["criteria"]["target"] == "가짜 조건 하나"
    assert files[f"episodes/{ep2}.json"]["criteria"]["target"] == "가짜 조건 둘"


def _fake_issue(month: str, topic: str, cid: str) -> dict[str, Any]:
    """가짜 월간호 한 호(채널 이름 · id 는 가짜)."""
    return {
        "schema": "monthly/1",
        "month": month,
        "topic": {"key": topic, "name": "가짜 주제"},
        "title": f"가짜 주제 · {month}호",
        "test": True,
        "published": "2027-02-02",
        "period": {"start": f"{month}-01", "end": f"{month}-28"},
        "note": "x",
        "weeks": [],
        "new_channels": [{"channel_id": cid, "title": "가짜 새 채널", "avatar_url": None}],
        "signals": {"naver": None, "news": []},
        "growth": None,
    }


def test_export_site_load_reports_reads_monthly_issues_and_index(tmp_path: pathlib.Path) -> None:
    """monthly/ 의 색인과 호를 reports/<YYYY-MM>/ 아래로 읽고, 주간 파일은 내보내지 않는다. 허용 채널은 파일 안의 channel_id."""
    from pipeline.export_site import load_reports

    folder = tmp_path / "reports"
    (folder / "2026-W51.json").parent.mkdir(parents=True)
    (folder / "2026-W51.json").write_text(json.dumps({"week": "2026-W51"}), encoding="utf-8")
    monthly = folder / "monthly"
    (monthly / "2027-01").mkdir(parents=True)
    index = {"issues": [{"month": "2027-01", "topic": "hiking", "name": "가짜 주제", "title": "x",
                         "published": "2027-02-02", "test": True}]}
    (monthly / "index.json").write_text(json.dumps(index), encoding="utf-8")
    (monthly / "2027-01" / "hiking.json").write_text(
        json.dumps(_fake_issue("2027-01", "hiking", "UCfakeZZZZZZZZZZZZZZZZZZ")), encoding="utf-8")
    files, allowed = load_reports(folder)
    assert set(files) == {"reports/index.json", "reports/2027-01/hiking.json"}
    assert files["reports/index.json"] == index
    assert allowed["reports/2027-01/hiking.json"] == {"UCfakeZZZZZZZZZZZZZZZZZZ"}
    assert "reports/2026-W51.json" not in files
    assert load_reports(tmp_path / "none") == ({}, {})
    assert load_reports(folder / "no-monthly-here") == ({}, {})


def test_export_site_load_reports_without_monthly_folder_is_empty(tmp_path: pathlib.Path) -> None:
    """monthly 폴더가 없으면(주간 파일만 있어도) 리포트 없음."""
    from pipeline.export_site import load_reports

    folder = tmp_path / "reports"
    folder.mkdir()
    (folder / "2026-W51.json").write_text(json.dumps({"week": "2026-W51"}), encoding="utf-8")
    assert load_reports(folder) == ({}, {})


def test_export_site_episodes_newest_added_first(world: Store) -> None:
    """편 설정에 나중에 넣은 편이 site.json 편 목록의 맨 앞(홈 「최신 TOP10 편」)에 온다."""
    later = "hiking-later"
    src = pathlib.Path(_cache()) / "episodes" / EP / "episode.json"
    data = json.loads(src.read_text("utf-8"))
    data["key"] = later
    folder = pathlib.Path(_cache()) / "episodes" / later
    folder.mkdir(parents=True)
    (folder / "episode.json").write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    episodes = dict(EPISODES, **{later: dict(EPISODES[EP], title="나중 편 TOP10")})
    bundles, _missing = load_bundles(pathlib.Path(_cache()) / "episodes", episodes)
    files, _ = build_site(
        world, episodes=episodes, topics=TOPIC_CFG, catalog=CATALOG,
        ranking_public=False, bundles=bundles, now=NOW, intros=None,
    )
    assert [e["key"] for e in files["site.json"]["episodes"]] == [later, EP]


def test_export_site_output_mode_default_follows_site_switch() -> None:
    from pipeline.export_site import output_mode

    assert output_mode({"ranking_public": False}, ranked_preview=False) == (False, "site")
    assert output_mode({"ranking_public": True}, ranked_preview=False) == (True, "site")


def test_export_site_output_mode_ranked_preview_uses_separate_folder() -> None:
    from pipeline.export_site import output_mode

    # 미리보기용 순위 화면은 공개 자료 폴더와 섞이지 않게 따로 쓴다
    assert output_mode({"ranking_public": False}, ranked_preview=True) == (True, "site-preview")
