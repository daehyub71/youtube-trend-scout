"""요청 관리 — 목록 · 완료 · 숨기기 (주제 · 제외 요청 Worker 의 D1 `channel-radar-requests`).

실행(web/worker 에서 wrangler 를 돌리므로 어디서 실행해도 된다):
    venv/bin/python scripts/requests_admin.py list [--status new|done|hidden]
    venv/bin/python scripts/requests_admin.py done <id>
    venv/bin/python scripts/requests_admin.py hide <id>

D1 은 `npx wrangler d1 execute channel-radar-requests --remote --json --command <SQL>` 로만 부른다.
`subprocess.run` 에 리스트 인자를 넘기고 shell 은 쓰지 않는다. 실행기는 주입할 수 있다.
바뀐 줄이 0 이면(없는 번호) 실패 코드 1 로 끝낸다.
"""

import argparse
import json
import pathlib
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from typing import Final

ROOT: Final[pathlib.Path] = pathlib.Path(__file__).resolve().parents[1]
WORKER_DIR: Final[pathlib.Path] = ROOT / "web" / "worker"
DB_NAME: Final[str] = "channel-radar-requests"
STATUSES: Final[tuple[str, ...]] = ("new", "done", "hidden")
LIST_LIMIT: Final[int] = 100

Runner = Callable[[list[str], pathlib.Path], subprocess.CompletedProcess[str]]


def subprocess_runner(args: list[str], cwd: pathlib.Path) -> subprocess.CompletedProcess[str]:
    """리스트 인자로 명령을 실행한다(shell 없음).

    Args:
        args: 실행할 명령과 인자.
        cwd: 작업 디렉토리(web/worker/).

    Returns:
        실행 결과.
    """
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, check=False)


def _run_first(sql: str, runner: Runner) -> dict[str, object]:
    """D1 원격에 SQL 한 문장을 보내고 첫 결과 묶음(dict)을 받는다.

    Raises:
        RuntimeError: wrangler 가 실패할 때.
        TypeError: 출력이 예상 모양이 아닐 때.
    """
    args = ["npx", "wrangler", "d1", "execute", DB_NAME, "--remote", "--json", "--command", sql]
    proc = runner(args, WORKER_DIR)
    if proc.returncode != 0:
        raise RuntimeError(f"wrangler 실패(종료 {proc.returncode}): {proc.stderr.strip()[:300]}")
    data: object = json.loads(proc.stdout)
    if isinstance(data, list) and not data:
        return {}
    first = data[0] if isinstance(data, list) else data
    if not isinstance(first, dict):
        raise TypeError("wrangler 출력 모양이 예상과 다르다")
    return first


def run_sql(sql: str, runner: Runner = subprocess_runner) -> list[dict[str, object]]:
    """D1 원격에 SQL 한 문장을 보내고 결과 줄을 받는다.

    Args:
        sql: 실행할 문장(값은 이미 검사된 정수 · 고정 문자열만 들어간다).
        runner: 명령 실행기(테스트에서 바꾼다).

    Returns:
        결과 줄 목록.

    Raises:
        RuntimeError: wrangler 가 실패하거나 출력이 예상 모양이 아닐 때.
    """
    rows = _run_first(sql, runner).get("results", [])
    return [dict(r) for r in rows] if isinstance(rows, list) else []


def run_write(sql: str, runner: Runner = subprocess_runner) -> int:
    """쓰기 문장을 보내고 바뀐 줄 수를 받는다.

    Args:
        sql: UPDATE 문장.
        runner: 명령 실행기(테스트에서 바꾼다).

    Returns:
        바뀐 줄 수.

    Raises:
        RuntimeError: wrangler 가 실패하거나 출력에 바뀐 줄 수가 없을 때.
    """
    meta = _run_first(sql, runner).get("meta")
    changes = meta.get("changes") if isinstance(meta, dict) else None
    if not isinstance(changes, int) or isinstance(changes, bool):
        raise TypeError("wrangler 출력에 바뀐 줄 수가 없다")
    return changes


def build_list_sql(status: str | None) -> str:
    """목록 질의를 만든다. 상태 값은 허용 목록에 있는 것만 받는다.

    Args:
        status: 상태 이름(없으면 전체).

    Returns:
        SQL 문장.

    Raises:
        ValueError: 허용되지 않은 상태 이름일 때.
    """
    columns = "id, kind, topic, conditions, message, channel, reason, created_at, status"
    if status is None:
        return f"SELECT {columns} FROM requests ORDER BY id DESC LIMIT {LIST_LIMIT}"
    if status not in STATUSES:
        raise ValueError(f"상태는 {', '.join(STATUSES)} 중 하나여야 한다")
    return f"SELECT {columns} FROM requests WHERE status = '{status}' ORDER BY id DESC LIMIT {LIST_LIMIT}"


def build_status_sql(request_id: int, status: str) -> str:
    """요청 한 건의 상태를 바꾸는 UPDATE 를 만든다. id 는 정수로만 받는다.

    Args:
        request_id: 요청 번호(양의 정수).
        status: 새 상태(done 또는 hidden).

    Returns:
        SQL 문장.

    Raises:
        ValueError: 번호가 양의 정수가 아니거나 상태가 허용되지 않을 때.
    """
    if isinstance(request_id, bool) or not isinstance(request_id, int) or request_id < 1:
        raise ValueError("번호는 1 이상의 정수여야 한다")
    if status not in STATUSES:
        raise ValueError(f"상태는 {', '.join(STATUSES)} 중 하나여야 한다")
    return f"UPDATE requests SET status = '{status}' WHERE id = {request_id}"


def _print_rows(rows: Sequence[Mapping[str, object]]) -> None:
    """목록을 한 줄씩 보인다. 글 칸은 줄바꿈을 공백으로 바꿔 한 줄에 둔다."""
    for row in rows:
        fields = [
            str(row.get("id")),
            str(row.get("created_at")),
            str(row.get("status")),
            str(row.get("kind")),
            str(row.get("topic") or row.get("channel") or ""),
            str(row.get("conditions") or row.get("reason") or ""),
            str(row.get("message") or ""),
        ]
        print("\t".join(" ".join(f.split()) for f in fields))


def main(argv: Sequence[str] | None = None, runner: Runner = subprocess_runner) -> int:
    """명령줄 진입점.

    Args:
        argv: 인자(없으면 sys.argv).
        runner: 명령 실행기(테스트 주입용).

    Returns:
        성공 0, 실패 1.
    """
    parser = argparse.ArgumentParser(description="주제 · 제외 요청 관리")
    sub = parser.add_subparsers(dest="command", required=True)
    list_cmd = sub.add_parser("list", help="최근 요청 목록")
    list_cmd.add_argument("--status", choices=STATUSES, default=None)
    for name in ("done", "hide"):
        cmd = sub.add_parser(name, help=f"요청 {name}")
        cmd.add_argument("id", type=int)
    args = parser.parse_args(argv)
    try:
        if args.command == "list":
            _print_rows(run_sql(build_list_sql(args.status), runner))
            return 0
        status = "done" if args.command == "done" else "hidden"
        changes = run_write(build_status_sql(args.id, status), runner)
        if changes == 0:
            print(f"실패: 요청 {args.id} 를 찾지 못했다", file=sys.stderr)
            return 1
        print(f"{status} 완료: 요청 {args.id}")
    except (RuntimeError, TypeError, ValueError) as err:
        print(f"실패: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
