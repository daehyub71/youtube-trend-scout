"""대본 게이트 — LLM 이 쓴 글(features · body · recommend)을 코드로 검사한다.

검사 항목: ① 숫자(자료에 없는 숫자 · 수량 표현) ② 다른 채널 이름(예비 채널 포함)
③ 금지 낱말 · 자료에 없는 한글 수 ④ 나이 · 연령대 · 성별 낱말(공개 태그에 있을 때만)
⑤ 길이 · 개수 · 추천 문형 ⑥ 따옴표 인용 제목의 근거.
낭독 전체 길이(READING_LEN)는 check_script 에서 본다.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any, Final

from pipeline.schema import Episode, EpisodeChannel, Script, ScriptCard
from pipeline.script import card_text, display_name

NUMBER_RE: Final[re.Pattern[str]] = re.compile(r"\d[\d,.]*")
QTY_RE: Final[re.Pattern[str]] = re.compile(r"[만천억]\s*(?:회|명|개|편|원|구독)")
AGE_DECADE_RE: Final[re.Pattern[str]] = re.compile(r"([1-9])0대")
AGE_YEARS_RE: Final[re.Pattern[str]] = re.compile(r"(\d{1,3})살")
# 한글 나이: 「서른 살」 「마흔대」 「사십대」 꼴 → 연령대
KOREAN_AGE_WORD_RE: Final[re.Pattern[str]] = re.compile(r"(스물|서른|마흔|쉰|예순|일흔)\s*(?:살|대|중반|초반|후반)")
KOREAN_AGE_TENS_RE: Final[re.Pattern[str]] = re.compile(r"(이십|삼십|사십|오십|육십|칠십)\s*대")
KOREAN_AGE_MAP: Final[dict[str, str]] = {
    "스물": "20대", "서른": "30대", "마흔": "40대", "쉰": "50대", "예순": "60대", "일흔": "70대",
    "이십": "20대", "삼십": "30대", "사십": "40대", "오십": "50대", "육십": "60대", "칠십": "70대",
}
GENDER_WORDS: Final[tuple[str, ...]] = ("남성", "남자", "여성", "여자")
GENDER_ALLOWED: Final[dict[str, tuple[str, ...]]] = {
    "female": ("여성", "여자"),
    "male": ("남성", "남자"),
}
# 한글 수: 「삼십만」 「백만」 「억」, 「일등」 꼴. 「만」 혼자(만나 등)는 수가 아니다.
KOREAN_COUNT_RE: Final[re.Pattern[str]] = re.compile(
    r"(?:[일이삼사오육칠팔구]?(?:십|백|천)|[일이삼사오육칠팔구])(?:만|억)|(?:일|이|삼)등"
)
QUOTE_RE: Final[re.Pattern[str]] = re.compile(r"[「『“\"]([^」』”\"]+)[」』”\"]")
TOKEN_RE: Final[re.Pattern[str]] = re.compile(r"[가-힣A-Za-z0-9]+")
SENTENCE_END_RE: Final[re.Pattern[str]] = re.compile(r"[.!?](?=\s|$)")
RECOMMEND_FORMS: Final[tuple[str, ...]] = ("라면", "다면", "분께")
# 낭독 말투: 문장 끝 「다」 앞이 「니」가 아니면 「~이다 · ~한다」체
PLAIN_END_RE: Final[re.Pattern[str]] = re.compile(r"(?<!니)다(?:[.!?]+|$)")

FEATURE_COUNT: Final[int] = 3
FEATURE_LEN: Final[tuple[int, int]] = (2, 10)
BODY_LEN: Final[tuple[int, int]] = (300, 450)
BODY_SENTENCES: Final[tuple[int, int]] = (4, 6)
RECOMMEND_LEN: Final[tuple[int, int]] = (15, 60)
# 카드 낭독 = 「N위는 ○○입니다. 소개 추천」: 이름 2~30자, 머리말 12자 · 사이 공백 1자 포함
READING_LEN: Final[tuple[int, int]] = (
    BODY_LEN[0] + RECOMMEND_LEN[0] + 14,
    BODY_LEN[1] + RECOMMEND_LEN[1] + 12 + 30,
)
QUOTE_MIN_LEN: Final[int] = 4
# 소개 글 마지막 문장에 들어가면 안 되는 대상 문구(누구에게 맞는지는 추천 한 줄에만 쓴다)
AUDIENCE_PHRASES: Final[tuple[str, ...]] = ("시청자에게", "분께", "분들께", "잘 맞습니다", "어울립니다")


def _numbers(text: str) -> set[str]:
    """숫자 토큰 집합(쉼표 제거, 끝 마침표 제거)."""
    return {token.replace(",", "").rstrip(".") for token in NUMBER_RE.findall(text)}


def _spaceless_pattern(name: str) -> re.Pattern[str]:
    """이름 글자 사이에 공백이 어떻게 끼어도 찾는 패턴(공백 뺀 이름 기준)."""
    chars = name.replace(" ", "")
    return re.compile(r"\s*".join(re.escape(c) for c in chars))


def channel_context(context: dict[str, Any], channel_id: str) -> dict[str, Any]:
    """채널 자료 한 묶음: 소개 글 · 영상 제목 목록(최근 제목 + 최고 인기 영상 제목).

    실물 context.json 모양(channels · reserve 목록)을 먼저 읽고, 예전 평평한 모양
    {channel_id: {"description", "video_titles"}} 도 받는다. 없으면 빈 값.

    Args:
        context: 비공개 채널 자료(context.json 읽은 값).
        channel_id: 채널 ID.

    Returns:
        {"description": str, "video_titles": [str]}.
    """
    for section in ("channels", "reserve"):
        rows = context.get(section)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict) or row.get("channel_id") != channel_id:
                continue
            titles = [str(t) for t in row.get("recent_titles", []) if isinstance(t, str) and t.strip()]
            top = row.get("top_video_title")
            if isinstance(top, str) and top.strip():
                titles.append(top)
            return {"description": str(row.get("description") or ""), "video_titles": titles}
    entry = context.get(channel_id)
    if isinstance(entry, dict):
        video_titles = [str(t) for t in entry.get("video_titles", []) if isinstance(t, str)]
        return {"description": str(entry.get("description") or ""), "video_titles": video_titles}
    return {"description": "", "video_titles": []}


def _tag_text(ch: EpisodeChannel) -> str:
    """공개 태그의 값 · 이름 · 근거를 한 줄로 이은 글."""
    return " ".join(f"{t.value} {t.label} {t.evidence}" for t in ch.attributes)


def _decade_in_tags(ch: EpisodeChannel, decade: str) -> bool:
    """공개 태그(값 · 이름)에 해당 연령대(예: 30대)가 있는지."""
    return any(decade in f"{t.value} {t.label}" for t in ch.attributes)


def _remove_own_name(text: str, ch: EpisodeChannel) -> str:
    """LLM 글에서 이 채널 자신의 이름(공백 사이 무관)을 지운다."""
    name = display_name(ch.title).replace(" ", "")
    if len(name) < 2:
        return text
    return _spaceless_pattern(name).sub(" ", text)


def _other_names(
    ch: EpisodeChannel,
    others: Sequence[EpisodeChannel],
    topic_words: Sequence[str] = (),
) -> set[str]:
    """다른 채널 이름 변형 집합: 공백 뺀 이름 · 라틴 꼬리(소문자) · 토막(한국어 4글자 · 라틴 3글자 이상).

    토막이 주제 낱말(topic_words)과 같으면(소문자·공백 제거 기준) 뺀다. 공백 뺀 전체 이름은 그대로 둔다.
    """
    topic_norm = {w.lower().replace(" ", "") for w in topic_words}
    names: set[str] = set()
    for other in others:
        if other.channel_id == ch.channel_id:
            continue
        # 비교 문장과 같은 규칙(공백 뺌 · 소문자)으로 맞춘다
        display = display_name(other.title).replace(" ", "").lower()
        if len(display) >= 2:
            names.add(display)
        for token in TOKEN_RE.findall(other.title):
            # 한국어 3글자 토막(「산으로」 · 「건강한」)은 흔한 낱말과 겹쳐 4글자 이상만, 라틴 · 숫자는 3글자 이상
            min_len = 4 if re.search(r"[가-힣]", token) else 3
            if len(token) >= min_len and token.lower() not in topic_norm:
                names.add(token.lower())
    return names


def check_card(
    card: ScriptCard,
    ch: EpisodeChannel,
    all_channels: list[EpisodeChannel],
    context: dict[str, Any],
    forbidden: dict[str, list[str]],
    reserve: Sequence[EpisodeChannel] = (),
    topic_words: Sequence[str] = (),
) -> list[str]:
    """카드 한 장의 LLM 글을 검사한다. 빈 목록이면 통과.

    Args:
        card: 검사할 카드(features · body · recommend 만 본다).
        ch: 이 카드의 채널 자료.
        all_channels: 이번 편 전체 채널(다른 채널 이름 검사용).
        context: 채널 자료(context.json 실물 모양 또는 평평한 모양, channel_context 가 읽는다).
        forbidden: 분류 → 금지 낱말 목록. 「person」 분류는 채널 자료에 있으면 허용.
        reserve: 예비 채널(다음 편용) — 이름도 다른 채널 이름으로 본다.
        topic_words: 편 주제 낱말(topics.json keywords). 다른 채널 제목의 토막이 이와 같으면 이름으로 보지 않는다.

    Returns:
        문제 문구 목록.
    """
    problems: list[str] = []
    fields = [*card.features, card.body, card.recommend]
    text = " ".join(fields)
    material = channel_context(context, ch.channel_id)
    # 근거 제목: 최근 영상 제목 + 자료 묶음의 최고 인기 영상 제목
    titles = list(material["video_titles"])
    if ch.top_video is not None and ch.top_video.title not in titles:
        titles.append(ch.top_video.title)
    source = " ".join([str(material["description"]), *titles])

    # ① 숫자: 자료(제목 · 소개)에 그대로 있는 숫자만 허용. 연령대 · 나이는 ④에서 본다.
    allowed = _numbers(source)
    bare = AGE_YEARS_RE.sub(" ", AGE_DECADE_RE.sub(" ", text))
    for token in sorted(_numbers(bare) - allowed):
        problems.append(f"자료에 없는 숫자: {token}")
    for match in QTY_RE.finditer(text):
        problems.append(f"수량 표현 금지: {match.group(0)}")

    # ② 다른 채널 이름 (이번 편 + 예비 채널, 공백 · 라틴 꼬리 · 토막 변형 포함)
    for other in [*all_channels, *reserve]:
        if other.channel_id == ch.channel_id:
            continue
        name = display_name(other.title)
        if len(name) >= 2 and name in text:
            problems.append(f"다른 채널 이름: {name}")
    spaceless = re.sub(r"\s+", "", text).lower()
    for name in sorted(_other_names(ch, [*all_channels, *reserve], topic_words)):
        if name in spaceless:
            problems.append(f"다른 채널 이름: {name}")

    # ③ 금지 낱말 (분류별, 「~」는 글자 그대로 찾지 않는다). person 은 자료에 있으면 허용.
    for category, words in forbidden.items():
        for word in words:
            needle = word.replace("~", "")
            if not needle or needle not in text:
                continue
            if category == "person" and needle in source:
                continue
            problems.append(f"금지 낱말 {category}: {word}")

    # ③′ 한글 수(삼십만 · 백만 · 일등): 자기 이름을 지운 뒤 자료에 있는 것만 허용
    scrubbed = _remove_own_name(text, ch)
    for match in KOREAN_COUNT_RE.finditer(scrubbed):
        word = match.group(0)
        if word not in source:
            problems.append(f"자료에 없는 한글 수: {word}")

    # ④ 나이 · 연령대: 공개 태그에 있을 때만 (숫자 · 한글 나이 모두)
    tags = _tag_text(ch)
    for match in AGE_DECADE_RE.finditer(text):
        decade = match.group(1)
        if f"{decade}0대" not in tags:
            problems.append(f"연령대 {decade}0대는 공개 태그에 없다")
    for match in AGE_YEARS_RE.finditer(text):
        years = match.group(1)
        if f"{years}살" not in tags and not re.search(rf"(?<!\d){years}(?!\d)", tags):
            problems.append(f"나이 {years}살은 공개 태그에 없다")
    korean_ages = [m.group(1) for m in KOREAN_AGE_WORD_RE.finditer(text)]
    korean_ages += [m.group(1) for m in KOREAN_AGE_TENS_RE.finditer(text)]
    for word in korean_ages:
        decade = KOREAN_AGE_MAP[word]
        if not _decade_in_tags(ch, decade):
            problems.append(f"나이 {word}({decade})는 공개 태그에 없다")

    # ④′ 성별 낱말: 공개 태그 gender 값과 맞을 때만
    genders = {t.value for t in ch.attributes if t.attr == "gender"}
    gender_ok: set[str] = set()
    for value, gender_words in GENDER_ALLOWED.items():
        if value in genders:
            gender_ok.update(gender_words)
    for word in GENDER_WORDS:
        if word in text and word not in gender_ok:
            problems.append(f"성별 낱말 {word}는 공개 태그에 없다")

    # ⑤ 말투 · 길이 · 개수 · 추천 문형
    for label, field in (("body", card.body), ("recommend", card.recommend)):
        if PLAIN_END_RE.search(field):
            problems.append(f"{label} 말투가 「~입니다 · ~합니다」체가 아니다")
    if len(card.features) != FEATURE_COUNT:
        problems.append(f"features 는 {FEATURE_COUNT}개여야 한다({len(card.features)}개)")
    for feature in card.features:
        if not FEATURE_LEN[0] <= len(feature) <= FEATURE_LEN[1]:
            problems.append(f"features 길이 {len(feature)}자: {feature}")
    if len(set(card.features)) != len(card.features):
        problems.append("features 가 서로 같다")
    if not BODY_LEN[0] <= len(card.body) <= BODY_LEN[1]:
        problems.append(f"body 길이 {len(card.body)}자({BODY_LEN[0]}~{BODY_LEN[1]}자)")
    sentences = len(SENTENCE_END_RE.findall(card.body))
    body_sentences = [s for s in SENTENCE_END_RE.split(card.body.strip()) if s.strip()]
    if body_sentences and any(phrase in body_sentences[-1] for phrase in AUDIENCE_PHRASES):
        problems.append("소개 글 마지막 문장이 시청자 대상 문장이다(누구에게 맞는지는 추천 한 줄에만)")
    if not BODY_SENTENCES[0] <= sentences <= BODY_SENTENCES[1]:
        problems.append(f"body 문장 수 {sentences}({BODY_SENTENCES[0]}~{BODY_SENTENCES[1]}문장)")
    if not RECOMMEND_LEN[0] <= len(card.recommend) <= RECOMMEND_LEN[1]:
        problems.append(f"recommend 길이 {len(card.recommend)}자(15~60자)")
    if not any(form in card.recommend for form in RECOMMEND_FORMS):
        problems.append("recommend 에 추천 문형(~라면 · ~다면 · ~분께)이 없다")

    # ⑥ 따옴표 인용(「」 『』 “” "") 은 4자 이상이고 그 채널 제목에 있어야 한다
    for field in fields:
        for raw in QUOTE_RE.findall(field):
            quoted = raw.strip()
            if len(quoted) < QUOTE_MIN_LEN:
                problems.append(f"인용이 너무 짧다(4자 이상): {quoted}")
            elif not any(quoted in title for title in titles):
                problems.append(f"인용 제목이 자료에 없다: {quoted}")
    return problems


def check_script(
    script: Script,
    ep: Episode,
    context: dict[str, Any],
    forbidden: dict[str, list[str]],
    topic_words: Sequence[str] = (),
) -> dict[str, list[str]]:
    """대본 전체를 검사한다. 채널마다 문제 목록(없으면 빈 목록).

    Args:
        script: 조립된 대본.
        ep: 편 자료 묶음(예비 채널 포함).
        context: 채널 자료(check_card 와 같다).
        forbidden: 금지 낱말.
        topic_words: 편 주제 낱말(check_card 와 같다).

    Returns:
        channel_id → 문제 목록.
    """
    by_channel = {card.channel_id: card for card in script.cards}
    result: dict[str, list[str]] = {}
    for ch in ep.channels:
        card = by_channel.get(ch.channel_id)
        if card is None:
            result[ch.channel_id] = ["카드가 없다"]
            continue
        problems = check_card(
            card, ch, ep.channels, context, forbidden, reserve=ep.reserve, topic_words=topic_words
        )
        length = len(card_text(card, ch))
        if not READING_LEN[0] <= length <= READING_LEN[1]:
            problems.append(f"낭독 길이 {length}자({READING_LEN[0]}~{READING_LEN[1]}자)")
        result[ch.channel_id] = problems
    return result
