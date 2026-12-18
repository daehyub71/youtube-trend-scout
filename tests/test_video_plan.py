"""영상 계산 · 조립 순수 함수 시험(가짜 이름만 쓴다)."""

from __future__ import annotations

import re

from pipeline.schema import (
    Episode,
    EpisodeChannel,
    Script,
    ScriptCard,
    VideoRef,
)
from pipeline.video_plan import (
    chapters,
    description,
    estimate_seconds,
    make_blocks,
    sino,
    split_outro,
    spoken,
    srt,
    timeline,
    video_data,
)

FAKE_ID = "UC" + "A" * 22


def _channel(rank: int, name: str, cid: str) -> EpisodeChannel:
    """가짜 채널 한 줄."""
    return EpisodeChannel(
        rank=rank,
        channel_id=cid,
        title=name,
        handle="",
        url=f"https://www.youtube.com/channel/{cid}",
        subscribers=1000 * rank,
        total_views=50000,
        video_count=40,
        long_count=30,
        short_count=10,
        avg_views_recent=900,
        total_views_recent=9000,
        n_used=10,
        recent_video_ids=["v1"],
        efficiency=0.5,
        upload_interval_days=7.0,
        top_video=VideoRef(video_id="vid" + str(rank), title="[SUB] 가짜 영상", views=500,
                           published_at="2026-01-01T00:00:00Z"),
        first_video_at="2020-01-01T00:00:00Z",
        channel_created_at="2019-01-01T00:00:00Z",
        last_upload_at="2026-12-01T00:00:00Z",
        eligible_reason="operator",
    )


def _fixture() -> tuple[Episode, Script]:
    """가짜 편 자료와 대본(10위 → 1위 카드)."""
    channels = [_channel(r, f"가짜채널{r}", f"UC{r:02d}" + "B" * 20) for r in range(1, 11)]
    cards = [
        ScriptCard(channel_id=ch.channel_id, rank=ch.rank, features=["가짜", "테스트", "샘플"],
                   body="첫 문장입니다. 둘째 문장입니다.", numbers="", recommend="추천 한 줄입니다.")
        for ch in channels
    ]
    cards.sort(key=lambda c: c.rank, reverse=True)
    ep = Episode(
        schema="episode/1",
        key="fake-longform",
        title="가짜 TOP10",
        asof="2026-12-17T01:27:22Z",
        criteria={"metric": "총 조회수", "exclude": "쇼츠 제외", "conditions": "긴 영상"},
        channels=channels,
    )
    script = Script(
        schema="script/1",
        episode_key="fake-longform",
        asof=ep.asof,
        intro="가짜 TOP10. 2026년 12월 17일 현재 자체 집계한 순위입니다. 10위부터 만나 보시죠.",
        cards=cards,
        outro="AI로 후보를 찾았습니다. 끝으로 순위를 매긴 자료입니다. 다음 편 주제를 남겨 주세요.",
    )
    return ep, script


def test_video_plan_spoken_counter_numbers() -> None:
    """순위 · 연도 · 만 단위 수가 한자어로 읽힌다."""
    assert spoken("10위") == "십 위"
    assert spoken("2026년") == "이천이십육 년"
    assert spoken("11만 2천") == "십일만 이천"
    assert sino(0) == "영"


def test_video_plan_spoken_names_and_marks() -> None:
    """영문 약어 · 「」 · 괄호 · 가운뎃점 처리."""
    assert spoken("TOP10 · YouTube") == "탑텐, 유튜브"
    assert spoken("AI와 API") == "에이아이와 에이피아이"
    assert spoken("「가짜」 채널") == "가짜 채널"
    assert "," in spoken("채널(가짜)입니다")
    assert "3.5" not in spoken("3.5점")


def test_video_plan_spoken_criteria_paren_and_units() -> None:
    """기준 앞 괄호는 읽지 않고, km 는 킬로미터로 읽는다."""
    assert spoken("총 조회수(쇼츠 제외, 지난 방송 포함) 기준으로") == "총 조회수 기준으로"
    assert spoken("38km 종주") == "삼십팔 킬로미터 종주"


def test_video_plan_split_outro_at_closing() -> None:
    """「끝으로」 문장부터 뒤를 떼어 낸다. 없으면 전부 앞."""
    before, after = split_outro("앞 글입니다. 끝으로 자료입니다. 뒤 말")
    assert before == "앞 글입니다."
    assert after.startswith("끝으로")
    assert split_outro("끝 없는 글") == ("끝 없는 글", "")


def test_video_plan_make_blocks_order_and_card_text() -> None:
    """블록 키는 intro · r10 … r01 · outro · table 순이고 카드 글은 card_text 와 같다."""
    ep, script = _fixture()
    blocks = make_blocks(ep, script)
    assert list(blocks) == ["intro", *[f"r{r:02d}" for r in range(10, 0, -1)], "outro", "table"]
    assert blocks["r10"]["cap"].startswith("10위는 가짜채널10입니다.")
    assert blocks["table"]["cap"].startswith("끝으로")
    assert "1위" not in blocks["r10"]["n"]


def test_video_plan_estimate_and_timeline() -> None:
    """어림은 7자/초, 시간표는 앞 여백 + (음성 + 간격) + 끝 여백."""
    assert estimate_seconds("가" * 14) == 2.0
    plan = timeline({"intro": 2.0, "r10": 3.0}, ["intro", "r10"], lead=0.6, gap=0.5, tail=4.0)
    scenes = plan["scenes"]
    assert scenes[0]["start"] == 0.0
    assert scenes[0]["speech_start"] == 0.6
    assert scenes[1]["start"] == scenes[0]["end"]
    assert scenes[1]["kind"] == "card" and scenes[1]["rank"] == 10
    assert plan["total"] == round(0.6 + (2.0 + 0.5) + (3.0 + 0.5) + 4.0, 3)
    assert scenes[-1]["end"] == plan["total"]


def test_video_plan_srt_shape_and_particle_space() -> None:
    """자막은 번호 · 시각 · 글 꼴이고, 영문 뒤 조사 앞 공백은 붙는다."""
    blocks = {"intro": {"cap": "API 로 만듭니다. 둘째 문장입니다.", "n": "에이피아이로 만듭니다. 둘째 문장입니다."}}
    scenes = [{"key": "intro", "kind": "intro", "rank": None, "start": 0.0, "end": 6.0,
               "speech_start": 0.5, "speech_end": 5.5}]
    text = srt(blocks, scenes)
    assert text.startswith("1\n00:00:00,500 --> ")
    assert "API로 만듭니다." in text
    assert re.search(r"\d\d:\d\d:\d\d,\d{3} --> \d\d:\d\d:\d\d,\d{3}", text)


def test_video_plan_chapters_and_description() -> None:
    """챕터는 0:00 인트로로 시작하고 끝 자료표로 끝난다. 설명란에는 고지와 채널 링크가 있다."""
    ep, _script = _fixture()
    scenes = [
        {"key": "intro", "kind": "intro", "rank": None, "start": 0.0, "end": 18.0},
        {"key": "r10", "kind": "card", "rank": 10, "start": 18.0, "end": 72.0},
        {"key": "table", "kind": "table", "rank": None, "start": 575.0, "end": 612.0},
    ]
    lines = chapters(scenes, {"r10": "가짜채널10"})
    assert lines[0] == "0:00 인트로"
    assert lines[1] == "0:18 10위 가짜채널10"
    assert lines[-1] == "9:35 끝 자료표"
    text = description(ep, lines)
    assert "YouTube 공식 순위가 아닙니다" in text
    assert "AI 활용 고지" in text
    assert "https://www.youtube.com/watch?v=v1" in text
    assert "https://www.youtube.com/channel/" not in text


def test_video_plan_video_data_orders_and_thumb() -> None:
    """화면 자료의 카드 · 표는 10위 → 1위, 썸네일은 영상 id 로 만든다."""
    ep, script = _fixture()
    data = video_data(ep, script, topic_name="가짜 주제")
    assert [c["rank"] for c in data["cards"]] == list(range(10, 0, -1))
    assert [row["rank"] for row in data["table"]] == list(range(10, 0, -1))
    assert data["cards"][0]["thumb"] == "https://i.ytimg.com/vi/vid10/hqdefault.jpg"
    assert data["cards"][0]["top_title"] == "가짜 영상"
    assert data["cards"][0]["lead"] == "첫 문장입니다."
    assert data["topic_name"] == "가짜 주제"


def test_video_plan_first_sentence_keeps_whole_sentence() -> None:
    """80자를 넘는 첫 문장도 「채널입니」처럼 글자 중간에서 자르지 않는다 (12-18 결함)."""
    from pipeline.video_plan import _first_sentence

    long = "가짜채널은 " + "아주 " * 24 + "긴 소개를 하는 채널입니다. 둘째 문장."
    first = _first_sentence(long)
    assert first.endswith("채널입니다.")
    too_long = "가짜채널은 " + "아주 " * 60 + "긴 채널입니다."
    cut = _first_sentence(too_long)
    assert cut.endswith("…")
    assert len(cut) <= 121
    assert not cut[:-1].endswith(" ")


def test_video_plan_screen_title_drops_tags_and_pictographs() -> None:
    """화면 제목은 [SUB] 꼬리표 · 국기 같은 그림 문자를 뗀다."""
    from pipeline.video_plan import screen_title

    assert screen_title("[SUB]가짜 산행 \U0001F1F0\U0001F1F7 첫 종주") == "가짜 산행 첫 종주"


def test_video_plan_video_data_recent_thumbs_skip_top() -> None:
    """최근 영상 그림은 대표 영상을 빼고 최대 셋, 제목은 받은 사전에서."""
    ep, script = _fixture()
    import dataclasses

    ch0 = ep.channels[0]
    top_id = ch0.top_video.video_id if ch0.top_video else ""
    ch = dataclasses.replace(ch0, recent_video_ids=[top_id, "r1", "r2", "r3", "r4"])
    ep = dataclasses.replace(ep, channels=[ch, *ep.channels[1:]])
    data = video_data(ep, script, titles={"r1": "[SUB]최근 가짜 영상"})
    card = next(c for c in data["cards"] if c["rank"] == ch.rank)
    assert [r["thumb"] for r in card["recent"]] == [f"https://i.ytimg.com/vi/{v}/hqdefault.jpg" for v in ("r1", "r2", "r3")]
    assert card["recent"][0]["title"] == "최근 가짜 영상"
    assert card["recent"][1]["title"] == ""


def test_video_plan_video_data_skips_operator_removed_videos() -> None:
    """운영자가 뺀 영상은 최근 그림에서 건너뛰고 다음 영상으로 채운다."""
    import dataclasses

    ep, script = _fixture()
    ch0 = ep.channels[0]
    ch = dataclasses.replace(ch0, recent_video_ids=["r1", "r2", "r3", "r4", "r5"])
    ep = dataclasses.replace(ep, channels=[ch, *ep.channels[1:]])
    data = video_data(ep, script, skip={"r1", "r2"})
    card = next(c for c in data["cards"] if c["rank"] == ch.rank)
    assert [r["thumb"].split("/")[-2] for r in card["recent"]] == ["r3", "r4", "r5"]


def test_video_plan_themes_use_known_css_vars() -> None:
    """편 색은 화면이 아는 변수 이름만 쓴다(오타면 덮이지 않고 기본색으로 남는다)."""
    from pathlib import Path

    from pipeline.video_plan import THEMES

    show = (Path(__file__).resolve().parents[1] / "video" / "show.html").read_text(encoding="utf-8")
    for theme in THEMES.values():
        for name, value in theme.items():
            assert f"--{name}:" in show
            assert value.startswith("#") or name.endswith("-rgb")


def test_video_plan_latest_video_skips_operator_removed() -> None:
    """최신 영상 링크는 운영자가 뺀 영상을 건너뛴다(없으면 None)."""
    from pipeline.video_plan import latest_video

    ep, _script = _fixture()
    import dataclasses

    ch = dataclasses.replace(ep.channels[0], recent_video_ids=["new1", "old2"])
    assert latest_video(ch) == "new1"
    assert latest_video(ch, skip={"new1"}) == "old2"
    assert latest_video(dataclasses.replace(ch, recent_video_ids=[])) is None


def test_video_plan_card_lines_time_rank_and_link() -> None:
    """유튜브 카드 줄: 카드 장면 시작 + 5초 · 순위 · 이름 · 최신 영상 링크, 10위 → 1위."""
    from pipeline.video_plan import card_lines

    ep, _script = _fixture()
    scenes = [
        {"key": "intro", "kind": "intro", "rank": None, "start": 0.0, "end": 12.0},
        {"key": "r10", "kind": "card", "rank": 10, "start": 12.0, "end": 59.0},
        {"key": "r09", "kind": "card", "rank": 9, "start": 59.0, "end": 106.0},
    ]
    lines = card_lines(ep, scenes, {"r10": "가짜채널10", "r09": "가짜채널9"})
    assert lines == [
        "0:17 10위 가짜채널10 https://www.youtube.com/watch?v=v1",
        "1:04 9위 가짜채널9 https://www.youtube.com/watch?v=v1",
    ]
