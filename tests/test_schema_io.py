"""pipeline.schema_io 테스트 — 왕복 · 검사 규칙 · 예시 파일. 가짜 자료만 쓴다."""

from __future__ import annotations

import copy
import dataclasses
import json
from pathlib import Path
from typing import Any

from pipeline.schema import (
    EPISODE_SCHEMA,
    SCRIPT_SCHEMA,
    Episode,
    EpisodeChannel,
    PublicTag,
    Script,
    ScriptCard,
    VideoRef,
)
from pipeline.schema_io import (
    episode_from_dict,
    episode_to_dict,
    script_from_dict,
    script_to_dict,
    validate_episode,
)

EXAMPLE = Path(__file__).resolve().parents[1] / "config" / "examples" / "episode.example.json"
CH_IDS = ["UC" + c * 22 for c in "ABC"]


def _channel(rank: int, cid: str, avg: int) -> EpisodeChannel:
    return EpisodeChannel(
        rank=rank,
        channel_id=cid,
        title=f"가짜 {rank}",
        handle="",
        url=f"https://www.youtube.com/channel/{cid}",
        subscribers=100,
        total_views=1000,
        video_count=10,
        long_count=8,
        short_count=2,
        avg_views_recent=avg,
        total_views_recent=avg,  # 테스트 자료: 합계는 평균과 같은 값으로 둔다
        n_used=2,
        recent_video_ids=["v1", "v2"],
        efficiency=None,
        upload_interval_days=None,
        top_video=VideoRef("v1", "가짜 제목", 10, "2026-01-01T00:00:00Z"),
        first_video_at="2020-01-01T00:00:00Z",
        channel_created_at="2020-01-01T00:00:00Z",
        last_upload_at="2026-01-01T00:00:00Z",
        eligible_reason="operator",
        attributes=[PublicTag("gender", "female", "여성", "가짜 근거")],
        close_call_with=[],
    )


def _episode(channels: list[EpisodeChannel], reserve: list[EpisodeChannel] | None = None) -> Episode:
    return Episode(
        schema=EPISODE_SCHEMA,
        key="fake-key",
        title="가짜 편",
        asof="2026-12-15T00:00:00Z",
        criteria={"metric": "m", "exclude": "e", "conditions": "c", "source_note": "s"},
        channels=channels,
        reserve=reserve or [],
    )


def _good() -> Episode:
    return _episode([_channel(1, CH_IDS[0], 500), _channel(2, CH_IDS[1], 400)])


def test_schema_io_episode_roundtrip_keeps_nested_values() -> None:
    """episode_to_dict 후 episode_from_dict 하면 원래 값과 같다(중첩 객체 포함)."""
    ep = _episode([_channel(1, CH_IDS[0], 500)], [_channel(2, CH_IDS[1], 400)])
    again = episode_from_dict(json.loads(json.dumps(episode_to_dict(ep))))
    assert again == ep
    assert isinstance(again.channels[0].top_video, VideoRef)
    assert isinstance(again.channels[0].attributes[0], PublicTag)


def test_schema_io_script_roundtrip() -> None:
    """Script 왕복이 같다(카드 목록 포함)."""
    script = Script(
        schema=SCRIPT_SCHEMA,
        episode_key="fake-key",
        asof="2026-12-15T00:00:00Z",
        intro="가짜 소개",
        cards=[ScriptCard(CH_IDS[0], 1, ["가", "나", "다"], "본문", "숫자", "추천")],
        outro="마무리",
    )
    again = script_from_dict(json.loads(json.dumps(script_to_dict(script))))
    assert again == script
    assert isinstance(again.cards[0], ScriptCard)


def test_schema_io_validate_accepts_good_episode() -> None:
    """규칙을 지킨 자료는 문제가 없다."""
    assert validate_episode(_good()) == []


def test_schema_io_validate_flags_wrong_schema() -> None:
    """schema 값이 다르면 문제로 잡는다."""
    ep = _good()
    bad = dataclasses.replace(ep, schema="episode/0")
    assert any("schema" in p for p in validate_episode(bad))


def test_schema_io_validate_flags_rank_gap() -> None:
    """rank 가 1부터 연속이 아니면 문제다."""
    ep = _episode([_channel(1, CH_IDS[0], 500), _channel(3, CH_IDS[1], 400)])
    assert any("rank" in p for p in validate_episode(ep))


def test_schema_io_validate_flags_bad_channel_id() -> None:
    """channel_id 형식(UC + 22자)이 아니면 문제다."""
    ep = _episode([_channel(1, "UCshort", 500)])
    assert any("channel_id" in p for p in validate_episode(ep))


def test_schema_io_validate_flags_avg_not_descending() -> None:
    """총 조회수가 내림차순이 아니면 문제다. 같은 값은 허용한다. 평균만 보고 통과시키지 않는다."""
    up = _episode([_channel(1, CH_IDS[0], 100), _channel(2, CH_IDS[1], 200)])
    same = _episode([_channel(1, CH_IDS[0], 100), _channel(2, CH_IDS[1], 100)])
    assert any("총 조회수" in p for p in validate_episode(up))
    assert validate_episode(same) == []
    # 평균은 내림차순이어도 총 조회수가 올라가면 문제다
    skew = _episode([_channel(1, CH_IDS[0], 100), _channel(2, CH_IDS[1], 90)])
    skew = _episode(
        [
            dataclasses.replace(skew.channels[0], total_views_recent=100),
            dataclasses.replace(skew.channels[1], total_views_recent=300),
        ]
    )
    assert any("총 조회수" in p for p in validate_episode(skew))


def test_schema_io_validate_flags_n_used_range_and_ids_length() -> None:
    """n_used 는 1~10, recent_video_ids 길이는 n_used 와 같아야 한다."""
    base = _channel(1, CH_IDS[0], 500)
    zero = dataclasses.replace(base, n_used=0, recent_video_ids=[])
    eleven = dataclasses.replace(base, n_used=11, recent_video_ids=["v"] * 11)
    mismatch = dataclasses.replace(base, n_used=3, recent_video_ids=["v"])
    assert validate_episode(_episode([zero]))
    assert validate_episode(_episode([eleven]))
    assert any("recent_video_ids" in p for p in validate_episode(_episode([mismatch])))


def test_schema_io_validate_flags_duplicate_channel() -> None:
    """같은 채널이 두 번 들어가면 문제다."""
    ep = _episode([_channel(1, CH_IDS[0], 500), _channel(2, CH_IDS[0], 400)])
    assert any("중복" in p for p in validate_episode(ep))


def test_schema_io_validate_flags_more_than_ten_channels() -> None:
    """channels 는 10개 이하다."""
    chans = [_channel(i + 1, "UC" + str(i) * 22, 1000 - i) for i in range(11)]
    assert any("10" in p for p in validate_episode(_episode(chans)))


def test_schema_io_validate_flags_bad_asof() -> None:
    """asof 가 ISO UTC 형식(…Z)이 아니면 문제다."""
    ep = dataclasses.replace(_good(), asof="2026-12-15 00:00")
    assert any("asof" in p for p in validate_episode(ep))


def test_schema_io_example_file_passes_validation() -> None:
    """config/examples/episode.example.json 은 가짜 3채널이고 검사를 통과한다."""
    data: dict[str, Any] = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    ep = episode_from_dict(copy.deepcopy(data))
    assert len(ep.channels) == 3
    assert all(c.channel_id.startswith("UC") and len(c.channel_id) == 24 for c in ep.channels)
    assert validate_episode(ep) == []



def test_schema_io_legacy_channel_fills_total_from_avg_times_n_used() -> None:
    """총 조회수 칸이 없는 옛 JSON 은 평균 × 편수로 채운다(근사, docstring 에 명시)."""
    ep = _episode([_channel(1, CH_IDS[0], 500)])
    raw = episode_to_dict(ep)
    for ch in raw["channels"]:
        del ch["total_views_recent"]
    restored = episode_from_dict(raw)
    assert restored.channels[0].total_views_recent == 500 * restored.channels[0].n_used
