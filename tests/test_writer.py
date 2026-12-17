"""writer 테스트 — 지시문 · 답 읽기 · 재요청 · Gemini 웹 틀. 가짜 Gemini 만 쓴다."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pipeline.schema import EPISODE_SCHEMA, Episode, EpisodeChannel, PublicTag, VideoRef
from pipeline.writer import build_prompt, parse_answer, write_cards

IDS = ["UC" + c * 22 for c in "ABC"]
FORBIDDEN: dict[str, list[str]] = {"appearance": ["예쁜"], "claims": ["1위"]}
TAIL = "처음 걷는 분들도 따라 하기 좋은 산행 기록을 꾸준히 올리고 있어서 자주 찾게 되는 채널입니다. 코스 정보와 준비물을 차분하게 정리해 주는 편이라 주말에 처음 산을 찾는 사람이 참고하기에 좋은 기록이 많고, 장비와 날씨 정보도 함께 적어 두어 산행 전에 미리 확인하기 편합니다. 같은 코스를 계절마다 다시 걸어 보는 시리즈도 이어 가고 있어서 한 곳을 오래 기억하게 만드는 힘이 있습니다. 하산 뒤 식사 장면과 동네 이야기를 함께 담아 산 밖의 일상까지 보는 재미도 있고, 다음 산행 코스를 고를 때도 참고할 만한 정보가 많습니다."
OK = {"features": ["가짜특징", "테스트태그", "예시표현"], "body": "가짜 소개 문장입니다. 두 번째 문장입니다. " + TAIL, "recommend": "산 길을 걷고 싶다면 보기 좋습니다."}
CTX = {
    cid: {"description": "1박 2일 산행", "video_titles": ["북한산 「능선 종주」 완주"]} for cid in IDS
}


def _ch(rank: int, cid: str) -> EpisodeChannel:
    top = VideoRef(video_id="t", title="북한산 「능선 종주」 완주", views=5, published_at="2024-01-01T00:00:00Z")
    return EpisodeChannel(
        rank=rank,
        channel_id=cid,
        title=f"가짜{rank} Fake{rank}",
        handle="",
        url="https://www.youtube.com/channel/" + cid,
        subscribers=10,
        total_views=20,
        video_count=3,
        long_count=2,
        short_count=1,
        avg_views_recent=5,
        total_views_recent=5,  # 테스트 자료: 합계는 평균과 같은 값으로 둔다
        n_used=2,
        recent_video_ids=["x"],
        efficiency=0.5,
        upload_interval_days=3.0,
        top_video=top,
        first_video_at="2019-01-01T00:00:00Z",
        channel_created_at="2019-01-01T00:00:00Z",
        last_upload_at="2026-01-01T00:00:00Z",
        eligible_reason="operator",
        attributes=[PublicTag("age", "30대", "30대", "본인 표현")],
    )


EP = Episode(
    schema=EPISODE_SCHEMA,
    key="hiking-female",
    title="가짜 테스트 편",
    asof="2026-12-15T00:00:00Z",
    criteria={"metric": "총 조회수", "exclude": "쇼츠"},
    channels=[_ch(1, IDS[0]), _ch(2, IDS[1]), _ch(3, IDS[2])],
)


def test_writer_prompt_has_rules_channels_and_json_format() -> None:
    """지시문: 역할 · 규칙 · 채널 자료 · JSON 출력 형식을 담고, 수치는 넣지 않는다."""
    prompt = build_prompt(EP, CTX, [IDS[0], IDS[1]])
    assert "대본 작가" in prompt
    assert "숫자" in prompt and "외모" in prompt
    assert "가짜1" in prompt and "가짜2" in prompt
    assert "가짜3" not in prompt
    assert "북한산 「능선 종주」 완주" in prompt
    assert IDS[0] in prompt
    assert '"features"' in prompt and '"recommend"' in prompt
    assert "소개 글: 300~450자, 4~6문장" in prompt


def test_writer_prompt_adds_representative_video_summaries() -> None:
    """대표 영상 요약이 넘어오면 채널 자료 줄로 넣고, 없으면 그 줄을 쓰지 않는다."""
    with_sum = build_prompt(EP, CTX, [IDS[0]], summaries={IDS[0]: ["겨울 설산 종주 기록"]})
    assert "대표 영상 요약:" in with_sum
    assert "- 겨울 설산 종주 기록" in with_sum
    without = build_prompt(EP, CTX, [IDS[0]])
    assert "대표 영상 요약:" not in without


def test_writer_summaries_for_episode_reads_cache_by_topic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """편 키 → 주제 → CACHE/summaries/<주제>.json 에서 채널별 요약을 최대 3편 모은다."""
    from pipeline import writer

    folder = tmp_path / "summaries"
    folder.mkdir()
    videos = {f"v{i}": {"channel_id": IDS[0], "summary": f"요약 {i}"} for i in range(4)}
    (folder / "hiking.json").write_text(json.dumps({"videos": videos}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(writer, "cache_dir", lambda: tmp_path)
    got = writer.summaries_for_episode("hiking-longform")
    assert got == {IDS[0]: ["요약 0", "요약 1", "요약 2"]}
    assert writer.summaries_for_episode("없는-편") == {}


def test_writer_parse_answer_handles_code_fence_and_chatter() -> None:
    """코드 펜스 · 앞뒤 잡담이 있어도 객체를 읽는다."""
    text = "네, 아래와 같습니다.\n```json\n" + json.dumps({IDS[0]: OK}, ensure_ascii=False) + "\n```\n끝."
    assert parse_answer(text) == {IDS[0]: OK}


@pytest.mark.parametrize("text", ["그냥 글입니다", '{"a": ', '["a", "b"]', '{"x": {"features": 3}}'])
def test_writer_parse_answer_rejects_bad_shape(text: str) -> None:
    """깨진 JSON · 모양이 다른 답은 ValueError."""
    with pytest.raises(ValueError):
        parse_answer(text)


def test_writer_write_cards_retries_with_problem_notes() -> None:
    """첫 답에 자료 밖 숫자가 있으면 문제 문구를 붙여 다시 요청하고, 둘째 답은 통과."""
    prompts: list[str] = []
    bad = dict(OK, body="구독자가 3만 명입니다. 두 번째 문장입니다.")
    answers = [
        json.dumps({IDS[0]: bad, IDS[1]: OK, IDS[2]: OK}, ensure_ascii=False),
        json.dumps({IDS[0]: OK}, ensure_ascii=False),
    ]

    def fake(prompt: str) -> str:
        prompts.append(prompt)
        return answers[len(prompts) - 1]

    written, failed = write_cards(EP, CTX, fake, FORBIDDEN, batch=5, retries=1)
    assert failed == {}
    assert set(written) == set(IDS)
    assert len(prompts) == 2
    assert "숫자" in prompts[1]
    assert "가짜1" in prompts[1]
    assert "가짜2" not in prompts[1]


def test_writer_write_cards_reports_cards_failing_to_the_end() -> None:
    """끝까지 문제가 남는 카드는 둘째 반환값에 문제와 함께 보고."""
    bad = dict(OK, body="1위 채널입니다. 두 번째 문장입니다.")
    answer = json.dumps({IDS[0]: bad, IDS[1]: OK, IDS[2]: OK}, ensure_ascii=False)
    written, failed = write_cards(EP, CTX, lambda _p: answer, FORBIDDEN, batch=5, retries=1)
    assert set(failed) == {IDS[0]}
    assert IDS[0] not in written
    assert set(written) == {IDS[1], IDS[2]}
    assert failed[IDS[0]]


def test_writer_gemini_web_script_has_no_waitfortimeout() -> None:
    """Gemini 웹 틀: 새 작업 공간 · 종료 호출을 쓰고, 옛 방식 대기는 쓰지 않는다."""
    source = (Path(__file__).resolve().parents[1] / "pipeline" / "ego" / "gemini.mjs").read_text(encoding="utf-8")
    assert "createTaskSpace(" in source
    assert "task.finish({ keep: [] })" in source or "task.finish({keep: []})" in source
    assert "waitForTimeout" not in source
    assert "taskSpace(" not in source.replace("createTaskSpace(", "")


def test_writer_render_script_replaces_every_job_placeholder() -> None:
    """주석에 __JOB__ 이 있어도 코드 자리까지 모두 바뀐다(12-15 실물 실행 결함)."""
    from pathlib import Path

    from pipeline.writer import GEMINI_SCRIPT, render_script

    out = render_script(GEMINI_SCRIPT.read_text(encoding="utf-8"), Path("/x/job.json"))
    assert "__JOB__" not in out
    assert '"/x/job.json"' in out


def test_writer_main_reuse_keeps_text_without_gemini(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """--reuse 는 Gemini 를 부르지 않고 기존 script.json 의 글로 다시 조립한다."""
    from pipeline import writer

    example = json.loads(Path("config/examples/episode.example.json").read_text(encoding="utf-8"))
    folder = tmp_path / "episodes" / example["key"]
    folder.mkdir(parents=True)
    (folder / "episode.json").write_text(json.dumps(example, ensure_ascii=False), encoding="utf-8")
    (folder / "context.json").write_text("{}", encoding="utf-8")
    cards = [
        {"channel_id": c["channel_id"], "features": ["손고친특징", "테스트태그", "예시표현"],
         "body": "손으로 고친 소개입니다. 두 번째 문장입니다.", "recommend": "산 길을 걷고 싶다면 보기 좋습니다."}
        for c in example["channels"]
    ]
    (folder / "script.json").write_text(json.dumps({"cards": cards}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv("YTS_CACHE_DIR", str(tmp_path))

    def boom(prompt: str) -> str:
        raise AssertionError("Gemini 를 부르면 안 된다")

    monkeypatch.setattr(writer, "gemini_web", boom)
    # 짧은 소개(150자 미만)라 기준 미달 → 파일은 저장하고 종료 코드 2
    assert writer.main(["--episode", example["key"], "--reuse"]) == 2
    out = json.loads((folder / "script.json").read_text(encoding="utf-8"))
    assert all("손으로 고친 소개입니다." in card["body"] for card in out["cards"])
    assert "기준 미달" in capsys.readouterr().out


def test_writer_main_reuse_missing_card_is_stopped_with_exit_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """--reuse 에서 글이 빠진 채널이 있으면 assemble 의 ValueError 를 「중단」으로 보고 종료 코드 1."""
    from pipeline import writer

    example = json.loads(Path("config/examples/episode.example.json").read_text(encoding="utf-8"))
    folder = tmp_path / "episodes" / example["key"]
    folder.mkdir(parents=True)
    (folder / "episode.json").write_text(json.dumps(example, ensure_ascii=False), encoding="utf-8")
    (folder / "context.json").write_text("{}", encoding="utf-8")
    (folder / "script.json").write_text(json.dumps({"cards": []}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv("YTS_CACHE_DIR", str(tmp_path))
    assert writer.main(["--episode", example["key"], "--reuse"]) == 1
    assert "중단" in capsys.readouterr().out


def test_writer_prompt_reads_real_context_shape() -> None:
    """실물 context.json 모양(channels 목록)의 소개 글 · 최근 제목 · 최고 영상 제목이 지시문에 들어간다."""
    real: dict[str, Any] = {
        "episode": "hiking-female",
        "asof": "2026-12-15T00:00:00Z",
        "failed": [],
        "truncated": False,
        "channels": [
            {
                "channel_id": IDS[0],
                "rank": 1,
                "description": "실물 소개 글입니다",
                "recent_titles": ["실물 최근 제목 하나"],
                "top_video_title": "실물 최고 영상",
            }
        ],
        "reserve": [],
    }
    prompt = build_prompt(EP, real, [IDS[0]])
    assert "실물 소개 글입니다" in prompt
    assert "실물 최근 제목 하나" in prompt
    assert "실물 최고 영상" in prompt


def test_writer_gemini_web_reports_missing_input_box_as_blocked() -> None:
    """입력칸이 시간 안에 안 보이면 blocked 결과로 넘긴다(handOff 경로)."""
    from pipeline.writer import GEMINI_SCRIPT

    source = GEMINI_SCRIPT.read_text(encoding="utf-8")
    assert "입력칸이 안 보인다 — 로그인 · 사람 확인 화면일 수 있다" in source
    assert "waitForSelector" in source


def test_writer_script_txt_prints_criteria_table_after_outro() -> None:
    """script.txt: 아웃트로 뒤에 [선정 기준 자료] 표를 낸다(10위 → 1위)."""
    from pipeline.script import assemble
    from pipeline.writer import _script_txt

    written = {cid: {"features": ["가", "나", "다"], "body": "x", "recommend": "y"} for cid in IDS}
    script = assemble(EP, written)
    text = _script_txt(script, EP, {})
    assert "[선정 기준 자료]" in text
    assert text.index("[아웃트로]") < text.index("[선정 기준 자료]")
    assert text.index("3위 ") < text.index("1위 ")
    assert "구독자 10명" in text
