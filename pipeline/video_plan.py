"""TOP10 영상 계산 · 조립 — 낭독 바꾸기 · 블록 · 시간표 · 자막 · 챕터 · 설명란 · 화면 자료.

화면(video/show.html)과 녹화 · 음성 · 조립은 다루지 않는다. 순수 함수만 둔다(외부 명령 없음).
글은 계약(video_contract.md)을 따른다: 자막 글(CAP)을 낭독 글(N)로 바꿔 음성을 만든다.
"""

from __future__ import annotations

import math
import re
from datetime import UTC, datetime, timedelta, timezone
from typing import Any, Final

from pipeline.schema import Episode, EpisodeChannel, Script
from pipeline.script import card_text, display_name

# 한자어 숫자 글자(0~9)
_DIGITS: Final[str] = "영일이삼사오육칠팔구"
# 자막 한 줄의 최대 글자 수(넘으면 나눈다)
SUB_LIMIT: Final[int] = 34
# 낭독 속도 어림(글자 / 초)
CHARS_PER_SEC: Final[float] = 7.0
# 블록 키 순서: 인트로 · 10위 → 1위 · 아웃트로 · 자료표
BLOCK_KEYS: Final[tuple[str, ...]] = (
    "intro",
    "r10",
    "r09",
    "r08",
    "r07",
    "r06",
    "r05",
    "r04",
    "r03",
    "r02",
    "r01",
    "outro",
    "table",
)
# 자막에서 영문 · 숫자 뒤 조사 앞 공백을 붙인다(본보기 SUBSP)
_SUBSP: Final[re.Pattern[str]] = re.compile(
    r"([A-Za-z0-9]) (?=(?:가|이|로|으로|을|를|은|는|에게|에|의|와|과|도|만)(?:[\s.,?]|$))"
)
_TAG_RE: Final[re.Pattern[str]] = re.compile(r"\[[^\]]{1,10}\]")
# 카드에서 대표 영상 뒤에 번갈아 보여 줄 최근 영상 수
RECENT_THUMBS: Final[int] = 3
# 유튜브 카드는 채널 소개가 시작되고 이만큼 뒤에 띄운다(순위 숫자가 먼저 보이게)
CARD_DELAY_S: Final[float] = 5.0

# 편(주제)마다 영상 화면 색 — video/show.html · thumb.html 의 CSS 변수(--이름)를 덮는다.
# 없는 주제는 기본(등산 편 색). 사용자 12-17 「2편은 배경색 · 배경 그림을 다르게」.
THEMES: Final[dict[str, dict[str, str]]] = {
    "gadgets": {
        "acc": "#2563EB",
        "acc-dark": "#1E40AF",
        "acc-soft": "#E3ECFD",
        "acc-mid": "#A9C4F8",
        "line": "#D3DFEE",
        "sub": "#C2410C",
        "sub-soft": "#FDEBDD",
        "sub-soft2": "#FBE2CC",
        "base": "#F3F8FB",
        "base-rgb": "243,248,251",
        "tint": "#E8F1FA",
    },
    # 셋째 편 AI 활용 — 보라 · 초록, 라일락 바탕(12-17)
    "ai-tools": {
        "acc": "#7C3AED",
        "acc-dark": "#5B21B6",
        "acc-soft": "#F1EAFE",
        "acc-mid": "#C9B3F9",
        "line": "#E2DAF3",
        "sub": "#047857",
        "sub-soft": "#DDF5EA",
        "sub-soft2": "#CDEFDF",
        "base": "#F8F6FD",
        "base-rgb": "248,246,253",
        "tint": "#EFEAFB",
    },
    # 넷째 편 책 리뷰: 숲 초록 + 겨자 금색, 크림 종이 바탕
    "books": {
        "acc": "#2F6B4F",
        "acc-dark": "#1F4D38",
        "acc-soft": "#E4F0E8",
        "acc-mid": "#A9CDB7",
        "line": "#E3DDCF",
        "sub": "#A16207",
        "sub-soft": "#FBF0D5",
        "sub-soft2": "#F6E4B8",
        "base": "#FBF8F1",
        "base-rgb": "251,248,241",
        "tint": "#F3EEE2",
    },
    # 국내 여행: 동백 빨강 + 쪽빛 남색, 한지 바탕(12-18)
    "travel-korea": {
        "acc": "#B91C1C",
        "acc-dark": "#7F1D1D",
        "acc-soft": "#FDECEC",
        "acc-mid": "#F5B5B5",
        "line": "#EBDCD8",
        "sub": "#1D4E89",
        "sub-soft": "#E2ECF7",
        "sub-soft2": "#D3E2F3",
        "base": "#FBF8F4",
        "base-rgb": "251,248,244",
        "tint": "#F6ECE8",
    },
    # 해외 여행: 지중해 청록 + 노을 주황, 옅은 하늘 바탕(12-18)
    "travel-abroad": {
        "acc": "#0E7490",
        "acc-dark": "#155E75",
        "acc-soft": "#E0F3F7",
        "acc-mid": "#A5DCE7",
        "line": "#D5E6EA",
        "sub": "#B45309",
        "sub-soft": "#FDF0DC",
        "sub-soft2": "#FAE3C2",
        "base": "#F4FAFB",
        "base-rgb": "244,250,251",
        "tint": "#E6F3F6",
    },
}
# 화면 제목에서 뗄 그림 문자(국기 · 기호 · 변형 선택자)
_PICTO_RE: Final[re.Pattern[str]] = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]")


def screen_title(title: str) -> str:
    """영상 제목을 화면용으로 정리한다 — [SUB] 같은 꼬리표와 그림 문자를 떼고 공백을 줄인다.

    Args:
        title: 원래 영상 제목.

    Returns:
        화면에 쓸 제목.
    """
    text = _PICTO_RE.sub("", _TAG_RE.sub("", title))
    return re.sub(r"\s{2,}", " ", text).strip()
_SENT_SPLIT: Final[re.Pattern[str]] = re.compile(r"(?<=[.?!])\s+")
# 「11만 2천」 꼴: 뒤에 붙는 한글 낱말(위 · 명 …)을 잡아 앞에 띄어 쓴다
_MIXED_MAN_RE: Final[re.Pattern[str]] = re.compile(r"(\d[\d,]*)만(?:\s*(\d[\d,]*)천)?(?=([가-힣]?))")
_PLAIN_RE: Final[re.Pattern[str]] = re.compile(r"(\d[\d,]*)(?:\.(\d+))?(?=([가-힣]?))")
_CLOSING_MARK: Final[str] = "끝으로"
_KST: Final[timezone] = timezone(timedelta(hours=9))


def _sino_small(n: int) -> str:
    """0 < n < 10000 을 한자어로 읽는다. 십 · 백 · 천 앞의 1 은 읽지 않는다.

    Args:
        n: 0 초과 10000 미만 정수.

    Returns:
        한자어 문자열(예: 2026 → 이천이십육, 10 → 십).
    """
    out = ""
    for unit, name in ((1000, "천"), (100, "백"), (10, "십")):
        digit = n // unit % 10
        if digit:
            out += ("" if digit == 1 else _DIGITS[digit]) + name
    last = n % 10
    if last:
        out += _DIGITS[last]
    return out


def sino(n: int) -> str:
    """0 이상 정수를 한자어로 읽는다. 만 단위는 앞 수를 그대로 읽는다.

    Args:
        n: 0 이상 정수.

    Returns:
        한자어(예: 112000 → 십일만 이천, 0 → 영).
    """
    if n == 0:
        return "영"
    man, rest = divmod(n, 10000)
    parts: list[str] = []
    if man:
        parts.append(sino(man) + "만")
    if rest:
        parts.append(_sino_small(rest))
    return " ".join(parts)


def _digits_read(text: str) -> str:
    """소수 자리 숫자를 하나씩 읽는다(5 → 오)."""
    return "".join(_DIGITS[int(c)] for c in text)


def spoken(text: str) -> str:
    """자막 글(CAP)을 낭독 글(N)로 바꾼다.

    「」 지우기 · 괄호 · 「·」 는 쉼표 · TOP10 · YouTube · AI · API 읽기 · 숫자는 한자어(뒤 낱말과 띄움).

    Args:
        text: 자막용 글.

    Returns:
        음성에 넣을 낭독 글.
    """
    out = text.replace("「", "").replace("」", "").replace("『", "").replace("』", "")
    # 기준 바로 앞 괄호(제외 조건)는 화면 · 아웃트로에 있으니 읽지 않는다 — 쉼표로 읽으면 문장이 끊긴다
    out = re.sub(r"\s*\([^)]*\)(?=\s*기준)", "", out)
    # 숫자 뒤 단위
    out = re.sub(r"(\d)\s*km\b", r"\1 킬로미터", out)
    out = re.sub(r"TOP ?10", "탑텐", out)
    out = re.sub(r"(?<![A-Za-z])API(?![A-Za-z])", "에이피아이", out)
    out = re.sub(r"(?<![A-Za-z])AI(?![A-Za-z])", "에이아이", out)
    out = re.sub(r"YouTube", "유튜브", out)
    out = re.sub(r"\s*·\s*", ", ", out)
    out = re.sub(r"\s*[(\[]\s*", ", ", out)
    out = re.sub(r"\s*[)\]]\s*", ", ", out)

    def _man(m: re.Match[str]) -> str:
        """만 · 천이 섞인 수를 한자어로."""
        total = int(m.group(1).replace(",", "")) * 10000
        if m.group(2):
            total += int(m.group(2).replace(",", "")) * 1000
        tail = " " if m.group(3) else ""
        return sino(total) + tail

    def _plain(m: re.Match[str]) -> str:
        """일반 수(소수 포함)를 한자어로. 뒤에 한글이 붙으면 띄운다."""
        whole = sino(int(m.group(1).replace(",", "")))
        if m.group(2):
            whole += f" 점 {_digits_read(m.group(2))}"
        tail = " " if m.group(3) else ""
        return whole + tail

    out = _MIXED_MAN_RE.sub(_man, out)
    out = _PLAIN_RE.sub(_plain, out)
    # 쉼표 정리: 겹친 쉼표 · 문장 부호 앞 쉼표 · 앞쪽 쉼표
    out = re.sub(r"(\s*,\s*){2,}", ", ", out)
    out = re.sub(r"\s*,\s*([.?!])", r"\1", out)
    out = re.sub(r"\s+", " ", out).strip()
    return out.strip(", ")


def split_outro(text: str) -> tuple[str, str]:
    """아웃트로 글을 「끝으로」 문장 앞과 뒤로 나눈다.

    Args:
        text: 아웃트로 전체 글.

    Returns:
        (앞부분, 「끝으로」부터 뒤). 「끝으로」가 없으면 (글, 빈 문자열).
    """
    idx = text.find(_CLOSING_MARK)
    if idx < 0:
        return text.strip(), ""
    return text[:idx].strip(), text[idx:].strip()


def make_blocks(episode: Episode, script: Script) -> dict[str, dict[str, str]]:
    """편 대본을 블록(키 → CAP · N)으로 나눈다.

    인트로 · 10위 → 1위 카드 · 아웃트로 앞 · 「끝으로」 자료표 안내. 카드 글은 card_text 와 같다.

    Args:
        episode: 편 자료 묶음(채널 이름용).
        script: 편 대본.

    Returns:
        블록 키 → {"cap": 자막 글, "n": 낭독 글}. 키 순서는 BLOCK_KEYS.
    """
    by_id = {ch.channel_id: ch for ch in episode.channels}
    raw: dict[str, str] = {"intro": script.intro}
    for card in script.cards:
        raw[f"r{card.rank:02d}"] = card_text(card, by_id[card.channel_id])
    before, after = split_outro(script.outro)
    raw["outro"] = before
    raw["table"] = after
    blocks: dict[str, dict[str, str]] = {}
    for key in BLOCK_KEYS:
        if key in raw:
            blocks[key] = {"cap": raw[key], "n": spoken(raw[key])}
    return blocks


def estimate_seconds(text: str) -> float:
    """낭독 글 길이로 음성 시간을 어림한다(7자/초).

    Args:
        text: 낭독 글.

    Returns:
        어림 초.
    """
    return len(text) / CHARS_PER_SEC


def timeline(
    durations: dict[str, float],
    order: list[str],
    lead: float = 0.6,
    gap: float = 0.5,
    tail: float = 4.0,
) -> dict[str, Any]:
    """블록 음성 길이로 장면 시각표를 만든다.

    장면 = 블록 하나(음성 길이 + gap). 첫 장면은 0초에서 시작하고 음성은 lead 뒤에 나온다.
    마지막 장면 끝에 tail 을 붙인다.

    Args:
        durations: 블록 키 → 음성 길이(초).
        order: 블록 키 순서.
        lead: 첫 음성 전 여백(초).
        gap: 블록 사이 간격(초).
        tail: 끝 여백(초).

    Returns:
        {"total": 전체 초, "scenes": [장면 사전]}. 장면 사전은 key · kind · rank · start · end
        와 음성 구간 speech_start · speech_end 를 가진다.
    """
    scenes: list[dict[str, Any]] = []
    cursor = lead
    prev_end = 0.0
    for i, key in enumerate(order):
        dur = float(durations[key])
        speech_start = cursor
        speech_end = cursor + dur
        end = speech_end + gap
        start = 0.0 if i == 0 else prev_end
        scenes.append(
            {
                "key": key,
                "kind": _kind(key),
                "rank": _rank(key),
                "start": round(start, 3),
                "end": round(end, 3),
                "speech_start": round(speech_start, 3),
                "speech_end": round(speech_end, 3),
            }
        )
        prev_end = end
        cursor = end
    if scenes:
        scenes[-1]["end"] = round(scenes[-1]["end"] + tail, 3)
    total = round(cursor + tail, 3)
    return {"total": total, "scenes": scenes}


def _kind(key: str) -> str:
    """블록 키 → 장면 종류(intro · card · outro · table)."""
    if key in ("intro", "outro", "table"):
        return key
    return "card"


def _rank(key: str) -> int | None:
    """카드 키(r10 등)에서 순위를 꺼낸다. 카드가 아니면 None."""
    if key.startswith("r") and key[1:].isdigit():
        return int(key[1:])
    return None


def _ts_srt(seconds: float) -> str:
    """초 → SRT 시각(00:00:00,000)."""
    ms_total = round(seconds * 1000)
    h, rem = divmod(ms_total, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _chunk(sentence: str, limit: int = SUB_LIMIT) -> list[str]:
    """한 문장을 limit 글자 안팎의 자막 줄로 나눈다(낱말 경계, 길이를 고르게).

    Args:
        sentence: 자막 문장 하나.
        limit: 줄 글자 수 기준.

    Returns:
        자막 줄 목록.
    """
    if len(sentence) <= limit:
        return [sentence]
    n = math.ceil(len(sentence) / limit)
    target = len(sentence) / n
    parts: list[str] = []
    cur = ""
    for word in sentence.split(" "):
        cand = f"{cur} {word}".strip()
        if cur and len(cand) > target * 1.08 and len(parts) < n - 1:
            parts.append(cur)
            cur = word
        else:
            cur = cand
    parts.append(cur)
    if len(parts) > 1 and len(parts[-1]) < 10:
        parts[-2] = f"{parts[-2]} {parts.pop()}"
    return parts


def srt(blocks: dict[str, dict[str, str]], scenes: list[dict[str, Any]]) -> str:
    """블록 글을 자막(SRT) 으로 만든다. 음성 구간 안에서 문장 길이 비례로 시각을 나눈다.

    문장 비중은 낭독 글(N) 문장 길이로 잰다(문장 수가 다르면 자막 글로 잰다).
    영문 · 숫자 뒤 조사 앞 공백은 붙인다.

    Args:
        blocks: make_blocks 결과.
        scenes: timeline 의 장면 목록(speech_start · speech_end 필요).

    Returns:
        SRT 본문.
    """
    cues: list[tuple[float, float, str]] = []
    for scene in scenes:
        block = blocks.get(str(scene["key"]))
        if block is None:
            continue
        cap_sents = [s for s in _SENT_SPLIT.split(block["cap"]) if s.strip()]
        n_sents = [s for s in _SENT_SPLIT.split(block["n"]) if s.strip()]
        weights_src = n_sents if len(n_sents) == len(cap_sents) else cap_sents
        weights = [max(len(s), 1) for s in weights_src]
        total_w = sum(weights)
        start = float(scene["speech_start"])
        dur = float(scene["speech_end"]) - start
        for sent, w in zip(cap_sents, weights, strict=True):
            sent_dur = dur * w / total_w
            pieces = _chunk(sent)
            piece_total = sum(len(p) for p in pieces)
            for piece in pieces:
                piece_dur = sent_dur * len(piece) / piece_total
                text = _SUBSP.sub(r"\1", piece)
                cues.append((start, start + piece_dur, text))
                start += piece_dur
            # 문장 경계에서 시각이 어긋나지 않게 맞춘다
            start = max(start, float(scene["speech_start"]))
    lines: list[str] = []
    for i, (a, b, text) in enumerate(cues, 1):
        lines.append(f"{i}\n{_ts_srt(a)} --> {_ts_srt(b)}\n{text}\n")
    return "\n".join(lines)


def _ts_chapter(seconds: float) -> str:
    """초 → 챕터 시각(m:ss, 한 시간 넘으면 h:mm:ss)."""
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def chapters(scenes: list[dict[str, Any]], names: dict[str, str]) -> list[str]:
    """장면별 챕터 줄을 만든다(「0:00 인트로」 …「끝 자료표」).

    Args:
        scenes: timeline 의 장면 목록.
        names: 카드 키(r10 …) → 채널 낭독 이름.

    Returns:
        「m:ss 이름」 꼴 줄 목록.
    """
    out: list[str] = []
    for scene in scenes:
        key = str(scene["key"])
        kind = str(scene["kind"])
        if kind == "intro":
            label = "인트로"
        elif kind == "card":
            label = f"{scene['rank']}위 {names.get(key, '')}".rstrip()
        elif kind == "outro":
            label = "마무리"
        else:
            label = "끝 자료표"
        out.append(f"{_ts_chapter(float(scene['start']))} {label}")
    return out


def _ko_date(iso: str) -> str:
    """ISO 시각을 한국 날짜(2026년 12월 17일)로 바꾼다(한국 시각 기준)."""
    text = iso.strip().replace("Z", "+00:00")
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    local = moment.astimezone(_KST)
    return f"{local.year}년 {local.month}월 {local.day}일"


def latest_video(ch: EpisodeChannel, skip: set[str] | None = None) -> str | None:
    """채널의 최신 영상 id(운영자가 뺀 영상은 건너뜀). recent_video_ids 는 최신순이다.

    Args:
        ch: 편 채널 자료.
        skip: 쓰지 않을 영상 id.

    Returns:
        영상 id, 없으면 None.
    """
    for vid in ch.recent_video_ids:
        if vid not in (skip or set()):
            return vid
    return None


def _watch(vid: str) -> str:
    """영상 id → 유튜브 시청 주소."""
    return f"https://www.youtube.com/watch?v={vid}"


def card_lines(
    episode: Episode, scenes: list[dict[str, Any]], names: dict[str, str], skip: set[str] | None = None
) -> list[str]:
    """유튜브 카드(재생 중 오른쪽 위 링크)용 줄: 카드 장면 시작 + 5초 · 순위 · 이름 · 최신 영상 링크.

    Args:
        episode: 편 자료 묶음.
        scenes: timeline 의 장면 목록(10위 → 1위 순).
        names: 카드 키(r10 …) → 채널 이름.
        skip: 쓰지 않을 영상 id.

    Returns:
        「m:ss N위 이름 주소」 줄 목록(최신 영상이 없는 채널은 뺀다).
    """
    by_rank = {ch.rank: ch for ch in episode.channels}
    out: list[str] = []
    for scene in scenes:
        if scene.get("kind") != "card" or scene.get("rank") not in by_rank:
            continue
        rank = int(scene["rank"])
        vid = latest_video(by_rank[rank], skip)
        if vid is None:
            continue
        name = names.get(str(scene["key"]), display_name(by_rank[rank].title))
        out.append(f"{_ts_chapter(float(scene['start']) + CARD_DELAY_S)} {rank}위 {name} {_watch(vid)}")
    return out


def description(episode: Episode, chapter_lines: list[str], skip: set[str] | None = None) -> str:
    """유튜브 설명란 초안을 만든다(제목 · 기준 · 자체 집계 고지 · AI 고지 · 챕터 · 채널별 최신 영상 링크).

    Args:
        episode: 편 자료 묶음.
        chapter_lines: chapters 결과.
        skip: 링크로 쓰지 않을 영상 id(운영자가 뺀 영상).

    Returns:
        설명란 본문(줄바꿈 포함).
    """
    metric = episode.criteria.get("metric", "")
    exclude = episode.criteria.get("exclude", "")
    lines = [
        f"제목 초안: {episode.title}",
        "",
        f"기준일: {_ko_date(episode.asof)}",
        f"순위 기준: {metric}({exclude})",
        ("자체 집계 순위입니다. 숫자는 YouTube Data API 공개 수치로 직접 계산했고, "
         "YouTube 공식 순위가 아닙니다."),
        "AI 활용 고지: 후보 채널 찾기와 소개 글 초안에 AI를 썼고, 숫자와 순위는 코드가 계산했습니다.",
        "",
        "챕터",
        *chapter_lines,
        "",
        "채널별 최신 영상",
    ]
    # 사용자 12-18 「영상 링크로요」 — 채널 주소 대신 최신 영상 주소(이전: 채널 링크)
    for ch in sorted(episode.channels, key=lambda c: c.rank):
        vid = latest_video(ch, skip)
        if vid is not None:
            lines.append(f"{ch.rank}위 {display_name(ch.title)} {_watch(vid)}")
    return "\n".join(lines) + "\n"


def _first_sentence(text: str, limit: int = 120) -> str:
    """소개 글의 첫 문장을 돌려준다. limit 글자를 넘으면 낱말 경계에서 자르고 「…」을 붙인다."""
    first = _SENT_SPLIT.split(text.strip(), maxsplit=1)[0]
    if len(first) <= limit:
        return first
    # 글자 중간에서 끊지 않는다(12-18 「채널입니」 결함)
    head = first[:limit].rsplit(" ", 1)[0].rstrip(" ,")
    return head + "…"


def video_data(
    episode: Episode,
    script: Script,
    topic_name: str = "",
    titles: dict[str, str] | None = None,
    skip: set[str] | None = None,
) -> dict[str, Any]:
    """화면용 자료(window.EP 의 내용)를 만든다. cards · table 은 10위 → 1위.

    Args:
        episode: 편 자료 묶음.
        script: 편 대본.
        topic_name: 화면에 쓸 주제 이름(예: 등산). 비면 편 제목을 쓴다.
        titles: 영상 id → 제목(최근 영상 미리보기 그림 아래 글). 없으면 제목 없이.
        skip: 화면에 쓰지 않을 영상 id(운영자가 뺀 영상 — 대표 영상이면 그림 없이).

    Returns:
        topic_name · title · asof · criteria · bg · cards · outro · table 을 담은 사전.
    """
    by_id = {ch.channel_id: ch for ch in episode.channels}
    ordered = sorted(script.cards, key=lambda c: c.rank, reverse=True)
    cards: list[dict[str, Any]] = []
    for card in ordered:
        ch = by_id[card.channel_id]
        top = ch.top_video
        top_title = screen_title(top.title) if top else ""
        cards.append(
            {
                "rank": card.rank,
                "name": display_name(ch.title),
                "features": list(card.features)[:3],
                "lead": _first_sentence(card.body),
                "recommend": card.recommend,
                "top_title": top_title,
                "thumb": f"https://i.ytimg.com/vi/{top.video_id}/hqdefault.jpg"
                if top and top.video_id not in (skip or set())
                else "",
                "recent": [
                    {"thumb": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg", "title": screen_title((titles or {}).get(vid, ""))}
                    for vid in [
                        v for v in ch.recent_video_ids if (not top or v != top.video_id) and v not in (skip or set())
                    ][:RECENT_THUMBS]
                ],
            }
        )
    table: list[dict[str, Any]] = []
    for ch in sorted(episode.channels, key=lambda c: c.rank, reverse=True):
        top = ch.top_video
        table.append(
            {
                "rank": ch.rank,
                "name": display_name(ch.title),
                "subscribers": ch.subscribers,
                "total_views_recent": ch.total_views_recent,
                "total_views": ch.total_views,
                "long_count": ch.long_count,
                "short_count": ch.short_count,
                "top_video_title": screen_title(top.title) if top else "",
                "top_video_views": top.views if top else 0,
            }
        )
    return {
        "topic_name": topic_name or episode.title,
        "title": episode.title,
        "asof": _ko_date(episode.asof),
        "criteria": {
            "metric": episode.criteria.get("metric", ""),
            "exclude": episode.criteria.get("exclude", ""),
            "conditions": episode.criteria.get("conditions", ""),
        },
        "bg": "bg.jpg",
        "cards": cards,
        "outro": {
            "ai": "후보 채널 찾기 ·\n소개 글 쓰기",
            "calc": "숫자와 순위 —\nYouTube 공개 수치로",
            "human": "주제에 맞는 채널인지 ·\n대본",
        },
        "table": table,
    }
