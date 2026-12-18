"""script_gate 테스트 — 카드 검사 ①~⑥ 과 전체 길이. 가짜 자료만 쓴다."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pipeline import script_gate
from pipeline.schema import (
    EPISODE_SCHEMA,
    Episode,
    EpisodeChannel,
    PublicTag,
    Script,
    ScriptCard,
    VideoRef,
)
from pipeline.script import display_name
from pipeline.script_gate import channel_context, check_card, check_script

IDS = ["UC" + c * 22 for c in "ABC"]
FORBIDDEN: dict[str, list[str]] = {
    "appearance": ["예쁜", "예쁘", "미모", "몸매", "외모", "얼굴", "귀여운", "귀엽", "섹시", "날씬", "몸무게"],
    "disparage": ["최악", "별로", "망한", "못생", "형편없"],
    "claims": ["1위", "최고의 유튜버", "공식", "인증", "레전드", "역대급"],
    "inference": ["추정", "아마도", "~인 것 같"],
    "person": ["엄마", "아빠", "주부", "직장인", "간호사", "군인", "교사", "대학생", "남편", "아내", "부부", "커플", "자녀", "출신", "전직", "은퇴"],
}
REAL_FORBIDDEN: dict[str, list[str]] = json.loads(
    (Path(__file__).resolve().parents[1] / "config" / "forbidden_words.json").read_text(encoding="utf-8")
)
TAIL = "처음 걷는 분들도 따라 하기 좋은 산행 기록을 꾸준히 올리고 있어서 자주 찾게 되는 채널입니다. 코스 정보와 준비물을 차분하게 정리해 주는 편이라 주말에 처음 산을 찾는 사람이 참고하기에 좋은 기록이 많고, 장비와 날씨 정보도 함께 적어 두어 산행 전에 미리 확인하기 편합니다. 같은 코스를 계절마다 다시 걸어 보는 시리즈도 이어 가고 있어서 한 곳을 오래 기억하게 만드는 힘이 있습니다. 하산 뒤 식사 장면과 동네 이야기를 함께 담아 산 밖의 일상까지 보는 재미도 있고, 다음 산행 코스를 고를 때도 참고할 만한 정보가 많습니다."
OK_BODY = "가짜 소개 문장입니다. 두 번째 문장입니다. " + TAIL
OK_REC = "산 길을 천천히 걷고 싶다면 보기 좋습니다."


def _video(title: str) -> VideoRef:
    return VideoRef(video_id="v", title=title, views=1, published_at="2024-01-01T00:00:00Z")


def _ch(rank: int, cid: str, title: str, attrs: list[PublicTag] | None = None) -> EpisodeChannel:
    return EpisodeChannel(
        rank=rank,
        channel_id=cid,
        title=title,
        handle="",
        url="https://www.youtube.com/channel/" + cid,
        subscribers=100,
        total_views=1,
        video_count=1,
        long_count=1,
        short_count=0,
        avg_views_recent=1,
        total_views_recent=1,  # 테스트 자료: 합계는 평균과 같은 값으로 둔다
        n_used=1,
        recent_video_ids=[],
        efficiency=None,
        upload_interval_days=None,
        top_video=None,
        first_video_at="2020-01-01T00:00:00Z",
        channel_created_at="2020-01-01T00:00:00Z",
        last_upload_at="2026-01-01T00:00:00Z",
        eligible_reason="operator",
        attributes=attrs or [],
    )


A = _ch(1, IDS[0], "가짜가 FakeA", [PublicTag("age", "30대", "30대", "본인 표현")])
B = _ch(2, IDS[1], "나비채널 NaviB")
CTX: dict[str, dict[str, Any]] = {
    IDS[0]: {"description": "1박 2일 산행 기록을 올립니다.", "video_titles": ["북한산 「능선 종주」 완주", "4,500m 설악 기록"]},
    IDS[1]: {"description": "짧은 등산 글", "video_titles": ["가벼운 등산"]},
}


def _card(
    features: list[str] | None = None,
    body: str = OK_BODY,
    recommend: str = OK_REC,
    rank: int = 1,
    cid: str = IDS[0],
) -> ScriptCard:
    return ScriptCard(
        channel_id=cid,
        rank=rank,
        features=features or ["가짜특징", "테스트태그", "예시표현"],
        body=body,
        numbers="",
        recommend=recommend,
    )


def _check(card: ScriptCard, ch: EpisodeChannel = A) -> list[str]:
    return check_card(card, ch, [A, B], CTX, FORBIDDEN)


def test_gate_clean_card_passes() -> None:
    """문제 없는 카드는 빈 목록."""
    assert _check(_card()) == []


def test_gate_rejects_digits_not_in_context() -> None:
    """① 자료에 없는 숫자는 문제."""
    problems = _check(_card(body="구독자가 3만 명입니다. 두 번째 문장입니다."))
    assert any("숫자" in p for p in problems)


def test_gate_allows_digits_that_appear_in_context_titles() -> None:
    """① 제목 · 소개에 그대로 있는 숫자(1박 2일 · 4,500m)는 허용."""
    body = "1박 2일 산행 기록을 올립니다. 4,500m 설악 코스도 다룹니다. " + TAIL
    assert _check(_card(body=body)) == []


def test_gate_rejects_quantity_words() -> None:
    """① 「만 회」 같은 수량 표현도 문제."""
    problems = _check(_card(body="조회수가 만 회를 넘었습니다. 두 번째 문장입니다."))
    assert any("숫자" in p or "수량" in p for p in problems)


def test_gate_rejects_other_channel_name() -> None:
    """② 다른 채널 이름이 들어가면 문제."""
    problems = _check(_card(body="나비채널 이야기를 함께 보세요. 두 번째 문장입니다."))
    assert any("다른 채널" in p for p in problems)


def test_gate_forbidden_words_report_category() -> None:
    """③ 금지 낱말은 분류와 낱말을 적는다."""
    problems = _check(_card(body="외모가 돋보이는 채널입니다. 두 번째 문장입니다."))
    assert any("appearance" in p and "외모" in p for p in problems)


def test_gate_forbidden_claims_and_inference() -> None:
    """③ 순위 주장 · 추측 표현도 문제."""
    problems = _check(_card(body="아마도 최고의 유튜버입니다. 두 번째 문장입니다."))
    assert any("claims" in p for p in problems)
    assert any("inference" in p for p in problems)


def test_gate_age_must_match_public_tag() -> None:
    """④ 연령대는 공개 태그에 있을 때만."""
    assert _check(_card(body="30대 등산가가 운영합니다. " + TAIL)) == []
    problems = _check(_card(body="50대 등산가가 운영합니다. 두 번째 문장입니다."))
    assert any("연령" in p or "나이" in p for p in problems)


def test_gate_female_word_is_allowed() -> None:
    """④ 「여성」은 공개 태그 gender=female 일 때만 허용."""
    female = _ch(1, IDS[0], "가짜가 FakeA", [PublicTag("gender", "female", "여성", "본인 표현")])
    assert _check(_card(body="여성 등산가가 운영합니다. " + TAIL), female) == []


@pytest.mark.parametrize(
    ("features", "expected_fragment"),
    [
        (["가", "나"], "features"),
        (["가", "나", "다라마바사아자차카"], "features"),
        (["같은말", "같은말", "다른말"], "features"),
    ],
)
def test_gate_features_count_length_unique(features: list[str], expected_fragment: str) -> None:
    """⑤ 특징 태그는 정확히 3개 · 2~10자 · 서로 다름."""
    problems = _check(_card(features=features))
    assert any(expected_fragment in p for p in problems)


def _body_of(sentences: int, length: int) -> str:
    """문장 수 sentences 개 · 전체 length 자인 소개 글(문장은 「입니다.」로 끝난다)."""
    rest = " ".join(["나입니다."] * (sentences - 1))
    head_len = length - len(rest) - (1 if rest else 0)
    head = "가" * (head_len - 4) + "입니다."
    return head + (" " + rest if rest else "")


def test_gate_body_length_and_sentence_count() -> None:
    """⑤ 소개는 300~450자, 4~6문장. 경계: 299자 실패 · 300자 통과 · 450자 통과 · 451자 실패 · 3문장 실패 · 7문장 실패."""
    assert _check(_card(body=_body_of(4, 300))) == []
    assert _check(_card(body=_body_of(6, 450))) == []
    assert any("body 길이" in p for p in _check(_card(body=_body_of(4, 299))))
    assert any("body 길이" in p for p in _check(_card(body=_body_of(4, 451))))
    assert any("body 문장 수" in p for p in _check(_card(body=_body_of(3, 350))))
    assert any("body 문장 수" in p for p in _check(_card(body=_body_of(7, 400))))
    assert any("body" in p for p in _check(_card(body="짧은 소개입니다.")))


def test_gate_recommend_form_and_length() -> None:
    """⑤ 추천 한 줄은 15~60자, 「~라면」 「~다면」 「~분께」 중 하나."""
    assert any("recommend" in p for p in _check(_card(recommend="좋습니다.")))
    assert any("recommend" in p for p in _check(_card(recommend="산을 걷는 사람에게 좋은 채널이 있습니다.")))


def test_gate_quoted_title_must_exist_in_context() -> None:
    """⑥ 따옴표 인용 제목은 그 채널 영상 제목에 있어야 한다."""
    ok = _check(_card(body="「능선 종주」 영상이 있습니다. " + TAIL))
    assert ok == []
    bad = _check(_card(body="「없는 제목 영상」을 올렸습니다. 두 번째 문장입니다."))
    assert any("인용" in p or "제목" in p for p in bad)


def test_gate_check_script_flags_cards_and_reading_length(monkeypatch: pytest.MonkeyPatch) -> None:
    """check_script: 채널별 문제 목록 + 낭독 길이 검사(범위는 이 테스트에서 좁게 바꾼다)."""
    monkeypatch.setattr(script_gate, "READING_LEN", (1000, 2000))
    ep = Episode(
        schema=EPISODE_SCHEMA,
        key="k",
        title="t",
        asof="2026-12-15T00:00:00Z",
        criteria={"metric": "m", "exclude": "e"},
        channels=[A, B],
    )
    good_card = _card(cid=IDS[0], rank=1)
    short_card = _card(cid=IDS[1], rank=2, body=OK_BODY, recommend=OK_REC)
    script = Script(
        schema="script/1",
        episode_key="k",
        asof=ep.asof,
        intro="i",
        cards=[short_card, good_card],
        outro="o",
    )
    result = check_script(script, ep, CTX, FORBIDDEN)
    assert set(result) == {IDS[0], IDS[1]}
    assert any("낭독" in p for p in result[IDS[1]])
    assert display_name(A.title) == "가짜가"


def test_gate_top_video_title_counts_as_source() -> None:
    """⑥ · ① 자료 묶음의 최고 인기 영상 제목(숫자 포함)은 인용 근거가 된다(12-15 실물 실행 결함)."""
    from dataclasses import replace

    top = replace(A, top_video=_video("가짜 계곡 걸어서 20분"))
    body = "「가짜 계곡 걸어서 20분」 영상이 있습니다. " + TAIL
    assert _check(_card(body=body), top) == []
    assert any("인용" in p for p in _check(_card(body=body), A))


def test_gate_recommend_accepts_bunkke_form() -> None:
    """⑤ 「~분께 추천」도 추천 문형으로 본다."""
    assert _check(_card(recommend="천천히 산길을 걷는 분께 잘 맞는 채널입니다.")) == []


# --- M3 독립 검증 지적 보강 ---

FEMALE_TAG = PublicTag("gender", "female", "여성", "본인 표현")
MALE_TAG = PublicTag("gender", "male", "남성", "본인 표현")
THIRTY_TAG = PublicTag("age", "30s", "30대", "본인 표현")


@pytest.mark.parametrize(
    ("body", "fragments"),
    [
        ("사십대 직장인의 기록입니다. 두 번째 문장입니다.", ["40대", "직장인"]),
        ("서른 살에 시작했습니다. 두 번째 문장입니다.", ["30대"]),
        ("두 아이의 엄마이자 간호사 출신입니다. 두 번째 문장입니다.", ["엄마", "간호사", "출신"]),
        ("남성 크리에이터입니다. 두 번째 문장입니다.", ["남성"]),
    ],
)
def test_gate_person_attributes_without_tags_are_flagged(body: str, fragments: list[str]) -> None:
    """① 한글 나이 · 성별 낱말 · 분류 낱말(person)은 태그 · 자료가 없으면 문제."""
    untagged = _ch(1, IDS[0], "가짜가 FakeA")
    problems = _check(_card(body=body), untagged)
    for fragment in fragments:
        assert any(fragment in p for p in problems), fragment


def test_gate_person_word_allowed_when_channel_material_has_it() -> None:
    """person 분류 낱말은 그 채널 자료(소개 · 제목)에 있으면 본인 표현으로 허용."""
    ctx: dict[str, dict[str, Any]] = {
        IDS[0]: {"description": "직장인이 올리는 주말 산행 기록", "video_titles": []}
    }
    problems = check_card(_card(body="직장인의 기록입니다. " + TAIL), A, [A, B], ctx, FORBIDDEN)
    assert not any("person" in p for p in problems)


def test_gate_age_and_gender_pass_with_matching_public_tags() -> None:
    """한글 나이 「서른 살」 · 「여성」은 공개 태그 30대 · female 과 맞으면 통과."""
    ch = _ch(1, IDS[0], "가짜가 FakeA", [THIRTY_TAG, FEMALE_TAG])
    assert _check(_card(body="서른 살 여성 등산가가 운영합니다. " + TAIL), ch) == []


def test_gate_gender_word_must_match_tag() -> None:
    """gender=male 태그면 「여성」 문제, 「남성」은 통과."""
    ch = _ch(1, IDS[0], "가짜가 FakeA", [MALE_TAG])
    assert any("여성" in p for p in _check(_card(body="여성 등산가가 운영합니다. " + TAIL), ch))
    assert _check(_card(body="남성 등산가가 운영합니다. " + TAIL), ch) == []


@pytest.mark.parametrize(
    ("phrase", "word"),
    [
        ("구독자 삼십만을 넘겼습니다.", "삼십만"),
        ("백만 조회수 영상도 여럿입니다.", "백만"),
        ("이 분야 일등 채널입니다.", "일등"),
    ],
)
def test_gate_korean_number_words_need_source(phrase: str, word: str) -> None:
    """③ 한글 수(삼십만 · 백만 · 일등)는 채널 자료에 없으면 문제."""
    problems = _check(_card(body=phrase + " " + TAIL))
    assert any(word in p and "자료에 없는" in p for p in problems)


def test_gate_plain_words_with_number_syllables_pass() -> None:
    """「천왕봉」 「백패킹」 「만나」 는 수 낱말이 아니므로 통과."""
    body = "천왕봉 산행과 백패킹 이야기입니다. 만나는 사람들의 기록입니다. " + TAIL
    assert _check(_card(body=body)) == []


def test_gate_own_name_with_number_syllables_is_allowed() -> None:
    """자기 채널 이름 「숲길에 백만걸음」 안의 「백만」은 한글 수 문제가 아니다."""
    me = _ch(1, IDS[2], "숲길에 백만걸음")
    body = "숲길에 백만걸음 채널이 올린 기록입니다. 숲길에백만걸음의 산행 이야기입니다. " + TAIL
    problems = check_card(_card(body=body, cid=IDS[2]), me, [me, B], CTX, FORBIDDEN)
    assert not any("백만" in p for p in problems)


RESERVE = [_ch(11, IDS[2], "가짜 숲길하랑 FakeHarang")]


@pytest.mark.parametrize("phrase", ["가짜 숲길 하랑 이야기입니다.", "FakeHarang 채널을 보세요.", "숲길하랑 채널도 좋습니다."])
def test_gate_reserve_channel_name_variants_are_flagged(phrase: str) -> None:
    """④ 예비 채널(reserve) 이름의 공백 변형 · 라틴 꼬리 · 3글자 이상 토막도 다른 채널 이름."""
    problems = check_card(_card(body=phrase + " " + TAIL), A, [A, B], CTX, FORBIDDEN, reserve=RESERVE)
    assert any("다른 채널" in p for p in problems)


@pytest.mark.parametrize("quote", ["『능선 종주』", "“능선 종주”", '"능선 종주"'])
def test_gate_quote_marks_of_all_kinds_are_checked(quote: str) -> None:
    """⑤ 「」 『』 “” "" 인용을 모두 검사한다."""
    assert _check(_card(body=f"{quote} 영상이 있습니다. " + TAIL)) == []
    bad = _check(_card(body="『없는 제목 영상』을 올렸습니다. 두 번째 문장입니다."))
    assert any("인용" in p for p in bad)


def test_gate_quote_under_four_chars_is_flagged() -> None:
    """⑤ 4자 미만 인용은 제목에 있어도 문제."""
    problems = _check(_card(body="「능선」이라는 말이 나옵니다. " + TAIL))
    assert any("짧" in p for p in problems)


def test_gate_checks_quotes_in_recommend_and_features() -> None:
    """⑤ 추천 · 특징 태그의 인용도 검사한다."""
    assert any("인용" in p for p in _check(_card(recommend="「없는 제목 영상」을 보신다면 좋습니다.")))
    assert any("인용" in p for p in _check(_card(features=["「없는 제목」", "테스트태그", "예시표현"])))


def test_gate_channel_context_reads_real_shape() -> None:
    """실물 context.json 모양(channels · reserve 목록)을 읽고 제목을 합친다."""
    ctx: dict[str, Any] = {
        "episode": "k",
        "asof": "x",
        "failed": [],
        "truncated": False,
        "channels": [
            {"channel_id": IDS[0], "rank": 1, "description": "소개 글", "recent_titles": ["최근 제목", ""], "top_video_title": "최고 영상"}
        ],
        "reserve": [
            {"channel_id": IDS[1], "rank": 11, "description": "예비 소개", "recent_titles": ["예비 제목"], "top_video_title": ""}
        ],
    }
    assert channel_context(ctx, IDS[0]) == {"description": "소개 글", "video_titles": ["최근 제목", "최고 영상"]}
    assert channel_context(ctx, IDS[1]) == {"description": "예비 소개", "video_titles": ["예비 제목"]}


def test_gate_channel_context_reads_flat_shape_and_missing() -> None:
    """예전 평평한 모양도 받고, 없는 채널은 빈 값."""
    flat: dict[str, Any] = {IDS[0]: {"description": "평평", "video_titles": ["평평 제목"]}}
    assert channel_context(flat, IDS[0]) == {"description": "평평", "video_titles": ["평평 제목"]}
    assert channel_context(flat, IDS[2]) == {"description": "", "video_titles": []}


def test_gate_uses_real_context_shape_for_quotes() -> None:
    """실물 모양 자료의 최근 제목을 인용하면 통과한다."""
    ctx: dict[str, Any] = {
        "channels": [
            {"channel_id": IDS[0], "rank": 1, "description": "실물 소개", "recent_titles": ["실물 최근 제목 영상"], "top_video_title": ""}
        ],
        "reserve": [],
    }
    body = "「실물 최근 제목 영상」을 올렸습니다. " + TAIL
    assert check_card(_card(body=body), A, [A, B], ctx, FORBIDDEN) == []


@pytest.mark.parametrize("word", ["이쁘", "늘씬", "미녀", "미남", "잘생"])
def test_gate_new_appearance_words_are_flagged(word: str) -> None:
    """⑦ 외모 낱말 추가분은 금지."""
    problems = check_card(_card(body=f"이 채널에는 {word} 장면이 많습니다. " + TAIL), A, [A, B], CTX, REAL_FORBIDDEN)
    assert any("appearance" in p for p in problems)


@pytest.mark.parametrize("phrase", ["산길을 자주 찾는 듯합니다.", "산길을 자주 찾는 듯하다.", "산길을 자주 찾는 것으로 보입니다."])
def test_gate_new_inference_words_are_flagged(phrase: str) -> None:
    """⑦ 추측 표현 추가분은 금지."""
    problems = check_card(_card(body=phrase + " " + TAIL), A, [A, B], CTX, REAL_FORBIDDEN)
    assert any("inference" in p for p in problems)


def test_gate_existing_sentences_do_not_hit_new_words() -> None:
    """⑦ 「바다가 보이는 카페」 「보여줍니다」 는 새 금지 낱말에 걸리지 않는다."""
    body = "바다가 보이는 카페에서 쉬는 영상을 보여줍니다. " + TAIL
    problems = check_card(_card(body=body), A, [A, B], CTX, REAL_FORBIDDEN)
    assert not any("금지 낱말" in p for p in problems)


def test_gate_real_config_has_person_category() -> None:
    """⑦ 설정 파일에 person 분류가 있다."""
    assert "직장인" in REAL_FORBIDDEN["person"]


def test_gate_requires_hamnida_style() -> None:
    """⑤ 낭독 말투 통일: 소개 · 추천은 「~입니다 · ~합니다」체만(「~이다 · ~한다」 섞이면 문제)."""
    plain = "혼자 산에 오르는 기록을 담은 채널이다. 계절마다 다른 풍경을 보여준다. " + TAIL
    assert any("말투" in p for p in _check(_card(body=plain)))
    assert any("말투" in p for p in _check(_card(recommend="천천히 산길을 걷고 싶다면 추천한다.")))
    assert _check(_card()) == []
    sea = "바다 낚시와 산행을 함께 즐기는 기록을 담습니다. 계절마다 다른 풍경을 보여줍니다. " + TAIL
    assert not any("말투" in p for p in _check(_card(body=sea)))


def test_gate_other_name_ignores_common_korean_word_token() -> None:
    """다른 채널 이름의 3글자 한국어 토막(「산으로」)은 흔한 낱말이라 본문에 나와도 문제가 아니다."""
    other = _ch(2, IDS[1], "산으로 가짜민")
    body = "주말마다 산으로 향하는 기록을 담습니다. 두 번째 문장입니다."
    problems = check_card(_card(body=body), A, [A, other], CTX, FORBIDDEN)
    assert not any("다른 채널 이름" in p for p in problems)


def test_gate_other_name_still_catches_long_korean_and_latin_tokens() -> None:
    """4글자 이상 한국어 토막과 3글자 이상 라틴 토막은 여전히 잡는다."""
    other = _ch(2, IDS[1], "가짜등산왕국 NaviB")
    problems = check_card(_card(body="가짜등산왕국 이야기입니다. 두 번째 문장입니다."), A, [A, other], CTX, FORBIDDEN)
    assert any("다른 채널 이름" in p for p in problems)
    problems = check_card(_card(body="navib 와 함께 걷습니다. 두 번째 문장입니다."), A, [A, other], CTX, FORBIDDEN)
    assert any("다른 채널 이름" in p for p in problems)


def test_gate_display_name_drops_trailing_period() -> None:
    """채널 이름 끝의 마침표는 낭독 이름에서 뗀다(「…입니다.입니다」 방지)."""
    assert display_name("가짜오늘도밖입니다.") == "가짜오늘도밖입니다"


def test_gate_other_name_skips_topic_word_token() -> None:
    """다른 채널 제목의 토막이 주제 낱말(topic_words)과 같으면 다른 채널 이름으로 보지 않는다."""
    other = _ch(2, IDS[1], "가짜원 바이브코딩")
    body = "바이브코딩으로 앱을 만드는 기록을 담습니다. 두 번째 문장입니다."
    problems = check_card(_card(body=body), A, [A, other], CTX, FORBIDDEN, topic_words=["바이브코딩"])
    assert not any("다른 채널 이름" in p for p in problems)
    # 공백 뺀 전체 표시 이름은 주제 낱말과 상관없이 여전히 잡는다
    spaced = "가짜원바이브코딩을 소개합니다. 두 번째 문장입니다."
    problems = check_card(_card(body=spaced), A, [A, other], CTX, FORBIDDEN, topic_words=["바이브코딩"])
    assert any("다른 채널 이름" in p for p in problems)


@pytest.mark.parametrize(
    ("other_title", "phrase"),
    [
        ("가짜 GPT Lab", "가짜gpt lab 채널"),
        ("가짜 GPT Lab", "가짜 GPT LAB 채널"),
        ("가짜등산 TV", "가짜등산tv 영상"),
    ],
)
def test_gate_other_full_name_with_latin_capitals_is_flagged(other_title: str, phrase: str) -> None:
    """다른 채널 전체 이름(공백 뺌)은 대소문자와 무관하게 본문에서 잡는다(라틴 대문자 포함)."""
    other = _ch(2, IDS[1], other_title)
    problems = check_card(_card(body=phrase + " " + TAIL), A, [A, other], CTX, FORBIDDEN)
    assert any("다른 채널 이름" in p for p in problems)


def test_gate_audience_last_sentence_is_problem() -> None:
    body = OK_BODY + " 산행을 즐기는 시청자에게 잘 맞습니다."
    problems = _check(_card(body=body))
    assert any("마지막 문장" in p for p in problems)


def test_gate_audience_phrase_in_middle_sentence_passes() -> None:
    body = "가짜 소개 문장입니다. 시청자에게 잘 맞는 두 번째 문장입니다. " + TAIL
    problems = _check(_card(body=body))
    assert not any("마지막 문장" in p for p in problems)
