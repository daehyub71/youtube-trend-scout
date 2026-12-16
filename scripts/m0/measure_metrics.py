"""M0 실측 T0-5: 대상 10채널의 「최근 10편 평균 조회수」 두 방법 비교.

방법 A: 긴 영상 재생목록(UULF) 15개에서 최근 10편.
방법 B: 업로드 재생목록(UU) 50개 → 길이 180초 초과만, 최근 10편. 쇼츠 재생목록(UUSH) 개수와 겹침도 센다.

표준 라이브러리만 쓴다. API 키는 프로젝트 .env 의 YOUTUBE_API_KEY 에서 읽고,
출력·저장·오류 본문 어디에도 키 값을 남기지 않는다(***로 가림). URL 도 출력하지 않는다.
모든 API 응답은 ~/.cache/youtube-trend-scout/m0/api/ 에 저장하고, 있으면 다시 부르지 않는다.
"""

from __future__ import annotations

import difflib
import json
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

PROJECT_DIR = Path(__file__).resolve().parents[2]
ENV_PATH = PROJECT_DIR / ".env"
CACHE_DIR = Path.home() / ".cache" / "youtube-trend-scout" / "m0"
API_CACHE_DIR = CACHE_DIR / "api"
RESULT_PATH = CACHE_DIR / "metrics_result.json"
CERT_PATH = "/etc/ssl/cert.pem"
API_BASE = "https://www.googleapis.com/youtube/v3/"

# 대상 목록(순위순, 이름 · 핸들 · 채널 id)은 저장소 밖 파일에서 읽는다.
# 형식: [{"rank": 1, "name": "…", "handle": "…" 또는 "", "channel_id": "UC…" 또는 ""}]
TARGETS_PATH = CACHE_DIR / "targets.json"


def load_targets(path: Path) -> list[tuple[str, str | None, str | None]]:
    """대상 목록을 순위순으로 읽는다. 빈 핸들 · 채널 id 는 None 으로 돌려준다.

    Args:
        path: targets.json 경로.

    Returns:
        (이름, 핸들 또는 None, 채널 id 또는 None) 목록.
    """
    rows = sorted(json.loads(path.read_text(encoding="utf-8")), key=lambda r: int(r["rank"]))
    return [(str(r["name"]), str(r["handle"]) or None, str(r["channel_id"]) or None) for r in rows]


# 참고 영상 집계 시점 (12-13). 방법 A 에서 이 시각 이후 게시 영상은 뺀다
CUTOFF_ISO = "2026-12-13T00:00:00Z"

REF_PATH = CACHE_DIR / "ref_values.json"

# ISO 8601 길이 (PT#H#M#S, 일 단위 포함) 정규식
ISO_DURATION = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?")

_CTX = ssl.create_default_context(cafile=CERT_PATH)
_KEY = ""
_UNITS = 0
_CALLS: dict[str, int] = {}  # 엔드포인트별 유닛 합계


def load_key() -> str:
    """프로젝트 .env 에서 YOUTUBE_API_KEY 값을 읽는다.

    Returns:
        API 키 문자열. 값은 어디에도 출력하지 않는다.

    Raises:
        SystemExit: 키 줄이 없거나 비어 있을 때.
    """
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("YOUTUBE_API_KEY="):
            value = line.split("=", 1)[1].strip().strip('"').strip("'")
            if value:
                return value
    raise SystemExit("YOUTUBE_API_KEY 를 .env 에서 찾지 못했다")


def _redact(text: str) -> str:
    """텍스트에서 API 키 값을 *** 로 바꾼다."""
    return text.replace(_KEY, "***") if _KEY else text


def fail(msg: str) -> None:
    """오류를 가린 뒤 지금까지의 유닛 합계를 찍고 종료한다.

    Args:
        msg: 오류 설명. 키 값은 자동으로 가린다.

    Raises:
        SystemExit: 항상 종료한다.
    """
    print(f"오류: {_redact(msg)}")
    print(f"유닛 합계(중단 시점): {_UNITS}")
    sys.exit(1)


def api(name: str, endpoint: str, **params: Any) -> dict[str, Any] | None:
    """YouTube Data API 를 한 번 부른다. 캐시가 있으면 호출하지 않는다.

    Args:
        name: 캐시 파일 이름(ASCII, 요청을 나타내는 이름).
        endpoint: 엔드포인트 이름 (예: "search", "videos").
        **params: 요청 파라미터. None 인 값은 보내지 않는다.

    Returns:
        응답 JSON dict. 404 이면 None (없음으로 기록).

    Raises:
        SystemExit: 404 가 아닌 HTTP 오류 또는 네트워크 오류.
    """
    global _UNITS
    cache_path = API_CACHE_DIR / f"{name}.json"
    if cache_path.exists():
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        return None if "_http_error" in cached else cached

    query = {k: v for k, v in params.items() if v is not None}
    query["key"] = _KEY
    url = API_BASE + endpoint + "?" + urllib.parse.urlencode(query)
    # search.list 는 100 유닛, 나머지는 1 유닛
    cost = 100 if endpoint == "search" else 1
    _UNITS += cost
    _CALLS[endpoint] = _CALLS.get(endpoint, 0) + cost

    try:
        with urllib.request.urlopen(url, context=_CTX, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        if err.code == 404:
            # 재생목록 없음 등 결정적 404 는 캐시해서 재실행 때 다시 부르지 않는다
            cache_path.write_text(json.dumps({"_http_error": 404}), encoding="utf-8")
            print(f"  [호출] {endpoint} {cost}유닛 {name} → 404 (없음)")
            return None
        body = _redact(err.read().decode("utf-8", errors="replace"))[:300]
        fail(f"{endpoint} {name} HTTP {err.code}: {body}")
    except urllib.error.URLError as err:
        fail(f"{endpoint} {name} 네트워크 오류: {err.reason}")

    cache_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(f"  [호출] {endpoint} {cost}유닛 {name}")
    return data


def parse_duration(text: str) -> int:
    """ISO 8601 길이 문자열을 초 단위 정수로 바꾼다.

    Args:
        text: 예) "PT4M13S", "PT1H2M", "P1DT2H".

    Returns:
        초 단위 길이. 형식이 맞지 않으면 -1.
    """
    m = ISO_DURATION.fullmatch(text)
    if m is None:
        return -1
    days, hours, minutes, seconds = (int(g) if g else 0 for g in m.groups())
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def norm(text: str) -> str:
    """비교용으로 공백을 지우고 소문자로 바꾼다."""
    return re.sub(r"\s+", "", text).lower()


def is_live(video: dict[str, Any]) -> bool:
    """라이브 방송 중이거나 예정인 영상인지 본다 (일반 영상 집계에서 뺀다)."""
    return video.get("snippet", {}).get("liveBroadcastContent", "none") != "none"


def find_by_handle(idx: int, handle: str) -> str | None:
    """핸들(@없이)로 채널 id 를 찾는다.

    Args:
        idx: 대상 번호(캐시 이름용).
        handle: 핸들 문자열.

    Returns:
        채널 id, 못 찾으면 None.
    """
    data = api(f"handle_{idx:02d}_{handle}", "channels", part="id,snippet,statistics", forHandle="@" + handle)
    items = (data or {}).get("items", [])
    return items[0]["id"] if items else None


def find_by_search(idx: int, name: str) -> str:
    """채널 이름으로 검색해 제목이 가장 비슷한 채널 id 를 고른다.

    후보 5개의 제목·구독자를 출력하므로 사람이 확인할 수 있다.

    Args:
        idx: 대상 번호(캐시 이름용).
        name: 찾을 채널 이름(한글).

    Returns:
        고른 채널 id.
    """
    data = api(f"search_{idx:02d}", "search", part="snippet", type="channel",
               q=name, maxResults=5, regionCode="KR")
    hits = [(it["id"]["channelId"], it["snippet"]["title"])
            for it in (data or {}).get("items", [])]
    if not hits:
        fail(f"검색 결과 없음: {name}")

    stats = api(f"search_{idx:02d}_subs", "channels", part="statistics",
                id=",".join(cid for cid, _ in hits))
    subs_map: dict[str, str] = {}
    for it in (stats or {}).get("items", []):
        st = it.get("statistics", {})
        hidden = st.get("hiddenSubscriberCount", False)
        subs_map[it["id"]] = "비공개" if hidden or "subscriberCount" not in st else st["subscriberCount"]

    for n, (cid, title) in enumerate(hits, start=1):
        print(f"  후보{n}: {title} | 구독자 {subs_map.get(cid, '?')} | {cid}")

    # 제목 유사도가 가장 높은 후보를 고른다 (사람 확인 필요)
    best = max(hits, key=lambda h: difflib.SequenceMatcher(None, norm(h[1]), norm(name)).ratio())
    print(f"  자동 선택(제목 유사도): {best[1]} — 사람 확인 필요")
    return best[0]


def playlist_video_ids(name: str, playlist_id: str, max_results: int) -> list[str] | None:
    """재생목록 첫 페이지의 video id 목록. 없는 재생목록이면 None."""
    data = api(name, "playlistItems", part="contentDetails",
               playlistId=playlist_id, maxResults=max_results)
    if data is None:
        return None
    return [it["contentDetails"]["videoId"] for it in data.get("items", [])]


def fetch_videos(prefix: str, video_ids: list[str]) -> dict[str, dict[str, Any]]:
    """video id 들의 상세(길이·조회수·게시일·라이브 여부)를 50개씩 받는다."""
    out: dict[str, dict[str, Any]] = {}
    for k in range(0, len(video_ids), 50):
        chunk = video_ids[k:k + 50]
        data = api(f"{prefix}_videos_{k // 50:02d}", "videos",
                   part="contentDetails,statistics,snippet,liveStreamingDetails",
                   id=",".join(chunk))
        for item in (data or {}).get("items", []):
            out[item["id"]] = item
    return out


def recent_ten_avg(items: list[dict[str, Any]]) -> tuple[int | None, list[str]]:
    """공개일 내림차순 10편의 평균 조회수(정수)와 video id 목록.

    Returns:
        (평균, video id 목록). 영상이 없으면 (None, []).
    """
    items = sorted(items, key=lambda v: v["snippet"]["publishedAt"], reverse=True)[:10]
    if not items:
        return None, []
    views = [int(v.get("statistics", {}).get("viewCount", 0)) for v in items]
    return round(sum(views) / len(views)), [v["id"] for v in items]


def method_a(idx: int, cid: str) -> dict[str, Any]:
    """방법 A: 긴 영상 재생목록(UULF) 15개 → 최근 10편.

    참고 영상 집계 시점(CUTOFF_ISO) 이후 게시 영상을 뺀 「A(12-13 기준)」도 함께 낸다.

    Returns:
        평균 A, 목록, 편수, 평균 A(12-13 기준), 그 목록·편수, 뺀 편 수.
        재생목록이 없으면 평균은 None.
    """
    ids = playlist_video_ids(f"A_longform_{idx:02d}", "UULF" + cid[2:], 15)
    if ids is None:
        return {"avg": None, "video_ids": [], "n": 0,
                "avg_cut": None, "video_ids_cut": [], "n_cut": 0, "removed": 0}
    videos = fetch_videos(f"A_{idx:02d}", ids)
    items = [videos[v] for v in ids if v in videos and not is_live(videos[v])]
    avg, vid_list = recent_ten_avg(items)
    before = [v for v in items if v["snippet"]["publishedAt"] < CUTOFF_ISO]
    removed = len(items) - len(before)
    avg_cut, vid_cut = recent_ten_avg(before)
    return {"avg": avg, "video_ids": vid_list, "n": len(vid_list),
            "avg_cut": avg_cut, "video_ids_cut": vid_cut, "n_cut": len(vid_cut),
            "removed": removed}


def method_b(idx: int, uploads_pl: str, cid: str) -> dict[str, Any]:
    """방법 B: 업로드 재생목록 50개 → 180초 초과만 최근 10편. 쇼츠 목록과 겹침도 센다.

    Returns:
        평균, video id 목록, 최근 50개 중 일반/쇼츠 수, 라이브 수, 쇼츠 목록 개수, 겹침 수.
    """
    ids = playlist_video_ids(f"B_uploads_{idx:02d}", uploads_pl, 50) or []
    videos = fetch_videos(f"B_{idx:02d}", ids)

    general: list[dict[str, Any]] = []
    short_ids: set[str] = set()
    live = 0
    for vid in ids:
        v = videos.get(vid)
        if v is None:
            continue
        if is_live(v):
            live += 1
            continue
        sec = parse_duration(v["contentDetails"]["duration"])
        if sec > 180:
            general.append(v)
        else:
            short_ids.add(vid)

    avg, vid_list = recent_ten_avg(general)

    # 쇼츠 재생목록(UUSH) 개수와, 180초 이하로 걸러진 것과의 겹침
    sh_ids = playlist_video_ids(f"B_shorts_{idx:02d}", "UUSH" + cid[2:], 50) or []
    return {
        "avg": avg,
        "video_ids": vid_list,
        "n": len(vid_list),
        "general50": len(general),
        "short50": len(short_ids),
        "live50": live,
        "shorts_playlist": len(sh_ids),
        "overlap": len(set(sh_ids) & short_ids),
    }


def main() -> int:
    """대상 10채널을 측정하고 표·순위·결과 파일을 낸다."""
    global _KEY
    _KEY = load_key()
    targets = load_targets(TARGETS_PATH)
    API_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    # 참고 영상이 말한 평균 값 (사람이 옮긴 표, 12-13 기준)
    ref_values: dict[str, Any] = json.loads(REF_PATH.read_text(encoding="utf-8"))

    rows: list[dict[str, Any]] = []
    for idx, (name, handle, known_id) in enumerate(targets, start=1):
        print(f"\n[참고 {idx}위 {name}]")
        cid: str | None = known_id
        if cid:
            print("  채널 id 고정(targets.json) 사용")
        elif handle:
            cid = find_by_handle(idx, handle)
            if cid:
                print(f"  핸들 @{handle} 로 찾음")
            else:
                print(f"  핸들 @{handle} 못 찾음 → 검색")
        if cid is None:
            cid = find_by_search(idx, name)

        detail = api(f"channel_{idx:02d}", "channels",
                     part="snippet,statistics,contentDetails", id=cid)
        item = (detail or {}).get("items", [])
        if not item:
            fail(f"채널 상세 없음: {name}")
        item = item[0]
        if not cid.startswith("UC"):
            fail(f"채널 id 형식 이상: {name}")

        st = item.get("statistics", {})
        subs = "비공개" if st.get("hiddenSubscriberCount") or "subscriberCount" not in st \
            else f"{int(st['subscriberCount']):,}"
        uploads_pl = item["contentDetails"]["relatedPlaylists"]["uploads"]
        if uploads_pl != "UU" + cid[2:]:
            print("  주의: 업로드 재생목록이 UU+id 규칙과 다르다 — API 값 사용")

        a = method_a(idx, cid)
        b = method_b(idx, uploads_pl, cid)
        avg_a = a["avg"]

        same: str
        if avg_a is None:
            same = "해당없음"
        else:
            same = "같음" if set(a["video_ids"]) == set(b["video_ids"]) else "다름"

        ref_avg = ref_values["avg10"].get(name)
        ratio = None if (avg_a is None or not ref_avg) else round(avg_a / ref_avg, 2)

        row = {
            "ref_rank": idx,
            "ref_name": name,
            "title": item["snippet"]["title"],
            "channel_id": cid,
            "subs": subs,
            "avg_a": avg_a,
            "n_a": a["n"],
            "avg_a_cut": a["avg_cut"],
            "n_a_cut": a["n_cut"],
            "removed_a": a["removed"],
            "ref_avg10": ref_avg,
            "ratio_a": ratio,
            "avg_b": b["avg"],
            "n_b": b["n"],
            "a_b_same": same,
            "general50": b["general50"],
            "short50": b["short50"],
            "live50": b["live50"],
            "shorts_playlist": b["shorts_playlist"],
            "overlap": b["overlap"],
            "video_ids_a": a["video_ids"],
            "video_ids_b": b["video_ids"],
        }
        rows.append(row)

    def fmt(v: int | None, n: int) -> str:
        return "없음" if v is None else f"{v:,} ({n}편)"

    print("\n| 순위 | 채널 제목 | 채널 id | 구독자 | 평균 A | A(12-13 기준) | 참고 값 | A ÷ 참고 | 평균 B | A/B 같음 | 50개 일반/쇼츠 | 쇼츠 목록 | 겹침 |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        cut = "없음" if r["avg_a_cut"] is None else f"{r['avg_a_cut']:,} ({r['n_a_cut']}편, {r['removed_a']}편 뺌)"
        ref_txt = "없음" if r["ref_avg10"] is None else f"{r['ref_avg10']:,}"
        ratio_txt = "없음" if r["ratio_a"] is None else f"{r['ratio_a']:.2f}"
        print(f"| {r['ref_rank']} | {r['title']} | {r['channel_id']} | {r['subs']} | "
              f"{fmt(r['avg_a'], r['n_a'])} | {cut} | {ref_txt} | {ratio_txt} | "
              f"{fmt(r['avg_b'], r['n_b'])} | {r['a_b_same']} | "
              f"{r['general50']} / {r['short50']} | {r['shorts_playlist']} | {r['overlap']} |")

    # 순위 판정: 평균 A 와 A(12-13 기준) 두 가지 (없음은 맨 뒤)
    ref_order = [name for name, _, _ in targets]
    orders: dict[str, list[str]] = {}
    matches: dict[str, bool] = {}
    for key, label in (("avg_a", "A"), ("avg_a_cut", "A(12-13)")):
        ranked = sorted(rows, key=lambda r, k=key: -1 if r[k] is None else r[k], reverse=True)
        orders[label] = [r["ref_name"] for r in ranked]
        matches[label] = orders[label] == ref_order
        print(f"\n{label} 내림차순: " + " > ".join(orders[label]))
        print(f"{label} 순위가 참고 순위와 같음: {'예' if matches[label] else '아니오'}")

    search_units = _CALLS.get("search", 0)
    print(f"\n총 유닛: {_UNITS} (search.list {search_units // 100}회×100 = {search_units}, 나머지 {_UNITS - search_units})")

    result = {
        "units_total": _UNITS,
        "units_by_endpoint": _CALLS,
        "order": orders,
        "order_matches_reference": matches,
        "rows": rows,
    }
    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULT_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"결과 저장: {RESULT_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
