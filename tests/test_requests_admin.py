"""요청 관리 스크립트 테스트 — 가짜 실행기로 wrangler 호출 모양과 실패 경로를 본다."""

from __future__ import annotations

import importlib.util
import json
import pathlib
import subprocess
import types

import pytest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "requests_admin.py"


def _load() -> types.ModuleType:
    spec = importlib.util.spec_from_file_location("requests_admin", SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


admin = _load()


class FakeRunner:
    """호출 인자를 기록하고 미리 정한 출력을 돌려주는 가짜 실행기."""

    def __init__(self, stdout: object = None, returncode: int = 0, stderr: str = "") -> None:
        self.calls: list[tuple[list[str], pathlib.Path]] = []
        self.stdout = stdout if stdout is not None else [{"results": [], "meta": {"changes": 1}}]
        self.returncode = returncode
        self.stderr = stderr

    def __call__(self, args: list[str], cwd: pathlib.Path) -> subprocess.CompletedProcess[str]:
        self.calls.append((args, cwd))
        return subprocess.CompletedProcess(args, self.returncode, json.dumps(self.stdout), self.stderr)


def test_requests_admin_list_uses_wrangler_list_args_and_worker_dir() -> None:
    runner = FakeRunner([{"results": [{"id": 1, "kind": "topic", "status": "new"}], "meta": {}}])
    admin.main(["list", "--status", "new"], runner=runner)
    args, cwd = runner.calls[0]
    assert args[:6] == ["npx", "wrangler", "d1", "execute", "channel-radar-requests", "--remote"]
    assert "--json" in args and "--command" in args
    assert cwd == admin.WORKER_DIR
    assert "WHERE status = 'new'" in args[-1]


def test_requests_admin_done_updates_one_row_by_int_id() -> None:
    runner = FakeRunner()
    assert admin.main(["done", "7"], runner=runner) == 0
    sql = runner.calls[0][0][-1]
    assert sql == "UPDATE requests SET status = 'done' WHERE id = 7"


def test_requests_admin_hide_sets_hidden_status() -> None:
    runner = FakeRunner()
    assert admin.main(["hide", "3"], runner=runner) == 0
    assert runner.calls[0][0][-1] == "UPDATE requests SET status = 'hidden' WHERE id = 3"


def test_requests_admin_missing_id_returns_one() -> None:
    runner = FakeRunner([{"results": [], "meta": {"changes": 0}}])
    assert admin.main(["done", "99"], runner=runner) == 1


def test_requests_admin_rejects_non_int_id() -> None:
    with pytest.raises(SystemExit):
        admin.main(["done", "1; DROP TABLE requests"], runner=FakeRunner())


def test_requests_admin_rejects_zero_and_negative_id() -> None:
    with pytest.raises(ValueError):
        admin.build_status_sql(0, "done")
    with pytest.raises(ValueError):
        admin.build_status_sql(-1, "hidden")


def test_requests_admin_rejects_unknown_status_in_list() -> None:
    with pytest.raises(ValueError):
        admin.build_list_sql("public")


def test_requests_admin_wrangler_failure_returns_one() -> None:
    runner = FakeRunner(returncode=1, stderr="auth failed")
    assert admin.main(["list"], runner=runner) == 1


def test_requests_admin_unexpected_output_is_error() -> None:
    runner = FakeRunner(stdout={"meta": {"changes": "many"}})
    assert admin.main(["done", "1"], runner=runner) == 1


def test_requests_admin_no_shell_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}

    def fake_run(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        seen["args"] = args
        seen["shell"] = kwargs.get("shell")
        return subprocess.CompletedProcess(args, 0, "[]", "")

    monkeypatch.setattr(admin.subprocess, "run", fake_run)
    admin.subprocess_runner(["npx", "wrangler"], admin.WORKER_DIR)
    assert isinstance(seen["args"], list)
    assert not seen["shell"]
