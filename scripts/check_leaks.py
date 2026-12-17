"""저장소에 올라갈 파일에 실제 채널 이름 · ID · 핸들이 들어 있는지 검사한다(D31 · N3).

저장소 밖 SQLite 의 채널 표를 바늘로 삼아, git 이 올릴 텍스트 파일(무시 목록 제외)을 훑는다.
출력에는 파일 경로 · 줄 번호만 남기고 일치한 값은 찍지 않는다. 저장소 DB 가 없으면 건너뛴다.

사용: python scripts/check_leaks.py   (문제 있으면 종료 코드 1)
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
# 설정에서 빠졌지만 문서 기록에 남은 주제 이름(흔한 말로 본다).
RETIRED_LABELS = ["은퇴/시니어 라이프"]
BINARY_SUFFIXES = {".jpg", ".jpeg", ".png", ".ico", ".woff", ".woff2", ".gif", ".webp"}
MIN_TITLE = 3  # 이보다 짧은 채널 이름은 흔한 낱말과 겹쳐 바늘로 쓰지 않는다
MIN_HANDLE = 4


def load_needles(db: Path) -> set[str]:
    """채널 ID · 이름 · 핸들을 바늘 집합으로 읽는다."""
    con = sqlite3.connect(db)
    try:
        rows = con.execute("SELECT channel_id, title, handle FROM channels").fetchall()
    finally:
        con.close()
    needles: set[str] = set()
    for cid, title, handle in rows:
        needles.add(str(cid))
        if title and len(title) >= MIN_TITLE:
            needles.add(str(title))
        if handle and len(handle) >= MIN_HANDLE:
            needles.add(str(handle))
    return needles


def tracked_files() -> list[Path]:
    """git 이 올릴 파일(이미 추적 + 무시 안 된 새 파일)."""
    out = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return [ROOT / line for line in out.splitlines() if line]


def scan(files: list[Path], needles: set[str]) -> list[str]:
    """일치한 파일 · 줄 번호 목록을 돌려준다(값은 넣지 않는다)."""
    problems: list[str] = []
    for path in files:
        if path.suffix.lower() in BINARY_SUFFIXES or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for no, line in enumerate(text.splitlines(), start=1):
            if any(n in line for n in needles):
                problems.append(f"{path.relative_to(ROOT)}:{no}")
    return problems


def generic_words() -> set[str]:
    """주제 설정에 쓰인 흔한 말 — 채널 이름이 이와 똑같으면 바늘에서 뺀다.

    주제 이름(「/」로 나눈 조각 포함) · 검색어 · 주제 낱말 · 레이더 검색어를 모은다.
    예: 채널 이름이 그냥 「시니어 라이프」 「북토크」인 경우 주제 이름 · 낱말과 부딪힌다.
    """

    def load(name: str) -> dict[str, Any]:
        data: dict[str, Any] = json.loads((ROOT / "config" / name).read_text(encoding="utf-8"))
        return data

    labels = [str(t["label"]) for t in load("topic_catalog.json")["topics"]] + RETIRED_LABELS
    words: set[str] = set()
    for topic in load("topics.json").values():
        labels.append(str(topic.get("label", "")))
        for key in ("queries", "keywords", "suffix_keywords", "compete_keywords", "news_keywords"):
            words.update(str(w).lstrip("-") for w in topic.get(key) or [])
    radar = load("radar.json")
    # radar.json 은 topics → 주제 → {naver_keywords, google_term, supply_query} 모양이다.
    for entry in (radar.get("topics") or {}).values():
        if isinstance(entry, dict):
            for value in entry.values():
                if isinstance(value, list):
                    words.update(str(w) for w in value)
                elif isinstance(value, str):
                    words.add(value)
    for label in labels:
        words.add(label)
        words.update(part.strip() for part in label.split("/") if part.strip())
    return {w for w in words if w.strip()}


def main() -> int:
    """검사를 돌려 결과를 한 줄씩 출력한다."""
    db = Path.home() / ".cache" / "youtube-trend-scout" / "db.sqlite"
    if not db.exists():
        print("SKIP 저장소 DB 없음")
        return 0
    problems = scan(tracked_files(), load_needles(db) - generic_words())
    for p in problems:
        print(f"실제 채널 흔적: {p}")
    print(f"검사 끝 — 문제 {len(problems)}건")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
