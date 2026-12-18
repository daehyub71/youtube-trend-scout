"""배포 직전 순위 자료 검사 — 공개 자료 · 빌드 결과에 순위 전용 값이 실제로 들어 있으면 실패한다.

수락 전 모드(D25)에서는 순위 전용 키(`pipeline.site_schema.RANKING_ONLY_KEYS`)에 **값이 있으면** 안 된다.
`"growth": null` 처럼 비워 둔 칸은 「수락 전이라 비움」 표시라 통과시킨다(12-18 첫 실제 배포에서 걸림).
JSON 파일은 읽어서 키를 따라가고, 그 밖의 글자 파일(html · txt · js)은 `"키": null` 이 아닌 경우만 잡는다.

실행: `venv/bin/python scripts/check_no_rank.py <폴더> [<폴더> ...]` — 문제가 있으면 파일 목록을 쓰고 종료 코드 1,
폴더가 없거나 읽지 못하면 종료 코드 2(닫힌 쪽으로 실패).
"""

import json
import re
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline.site_schema import RANKING_ONLY_KEYS

TEXT_SUFFIXES = {".html", ".txt", ".js", ".rsc", ".json"}


def _json_hits(value: Any, keys: frozenset[str]) -> Iterator[str]:
    """JSON 값 안에서 값이 비어 있지 않은 순위 키 이름을 낸다."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if key in keys and inner is not None:
                yield key
            yield from _json_hits(inner, keys)
    elif isinstance(value, list):
        for inner in value:
            yield from _json_hits(inner, keys)


def text_pattern(keys: Iterable[str]) -> re.Pattern[str]:
    """글자 파일용 정규식 — `"키":` 뒤가 null 이 아닌 경우(따옴표 이스케이프 포함)."""
    names = "|".join(sorted(re.escape(k) for k in keys))
    return re.compile(r'\\?"(' + names + r')\\?"\s*:\s*(?!null\b)')


def file_hits(path: Path, keys: frozenset[str], pattern: re.Pattern[str]) -> list[str]:
    """파일 하나에서 걸린 키 이름 목록(중복 없이)을 돌려준다."""
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix == ".json":
        try:
            return sorted(set(_json_hits(json.loads(text), keys)))
        except ValueError:
            pass  # JSON 이 아니면 글자 규칙으로
    return sorted({m.group(1) for m in pattern.finditer(text)})


def scan(dirs: list[Path], keys: frozenset[str] = RANKING_ONLY_KEYS) -> dict[str, list[str]]:
    """폴더들을 훑어 파일 → 걸린 키 목록을 돌려준다.

    Args:
        dirs: 검사할 폴더들.
        keys: 순위 전용 키.

    Returns:
        문제 있는 파일 경로(문자열) → 키 목록. 비어 있으면 통과.

    Raises:
        FileNotFoundError: 폴더가 없을 때.
    """
    pattern = text_pattern(keys)
    found: dict[str, list[str]] = {}
    for base in dirs:
        if not base.is_dir():
            raise FileNotFoundError(str(base))
        for path in sorted(base.rglob("*")):
            if path.is_file() and path.suffix in TEXT_SUFFIXES:
                hits = file_hits(path, keys, pattern)
                if hits:
                    found[str(path.relative_to(base))] = hits
    return found


def main(argv: list[str]) -> int:
    """명령 진입점. 통과 0 · 순위 값 발견 1 · 폴더 오류 2."""
    if not argv:
        print("사용: check_no_rank.py <폴더> [<폴더> ...]", file=sys.stderr)
        return 2
    try:
        found = scan([Path(a) for a in argv])
    except OSError as exc:
        print(f"검사 실패: {exc}", file=sys.stderr)
        return 2
    for name, hits in found.items():
        print(f"{name}: {', '.join(hits)}", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
