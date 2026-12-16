"""저장소에 올라갈 파일에 실제 채널 이름 · ID · 핸들이 들어 있는지 검사한다(D31 · N3).

저장소 밖 SQLite 의 채널 표를 바늘로 삼아, git 이 올릴 텍스트 파일(무시 목록 제외)을 훑는다.
출력에는 파일 경로 · 줄 번호만 남기고 일치한 값은 찍지 않는다. 저장소 DB 가 없으면 건너뛴다.

사용: python scripts/check_leaks.py   (문제 있으면 종료 코드 1)
"""

from __future__ import annotations

import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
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


def main() -> int:
    """검사를 돌려 결과를 한 줄씩 출력한다."""
    db = Path.home() / ".cache" / "youtube-trend-scout" / "db.sqlite"
    if not db.exists():
        print("SKIP 저장소 DB 없음")
        return 0
    problems = scan(tracked_files(), load_needles(db))
    for p in problems:
        print(f"실제 채널 흔적: {p}")
    print(f"검사 끝 — 문제 {len(problems)}건")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
