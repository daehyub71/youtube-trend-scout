"""예약 실행 스크립트 · plist 테스트 — 자리표시를 채운 plist 가 읽히고, 배포 dry-run 이 토큰을 드러내지 않는다."""

from __future__ import annotations

import json
import plistlib
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAUNCHD_DIR = ROOT / "scripts" / "launchd"
SCRIPTS = sorted((ROOT / "scripts").glob("*.sh"))
FAKE_TOKEN = "FAKE-TOKEN-VALUE-0123"


def _load_plist(name: str, home: Path) -> dict:
    """자리표시(__ROOT__ · __HOME__)를 채운 뒤 plist 를 읽는다."""
    text = (LAUNCHD_DIR / name).read_text(encoding="utf-8")
    text = text.replace("__ROOT__", str(ROOT)).replace("__HOME__", str(home))
    assert "__ROOT__" not in text and "__HOME__" not in text
    return plistlib.loads(text.encode("utf-8"))


def test_launchd_daily_plist_parses_and_runs_0630(tmp_path: Path) -> None:
    """일일 plist 는 매일 06:30 에 daily_snapshot.sh 를 돌린다."""
    data = _load_plist("com.youtube-trend-scout.daily.plist", tmp_path)
    assert data["Label"] == "com.youtube-trend-scout.daily"
    assert data["StartCalendarInterval"] == {"Hour": 6, "Minute": 30}
    assert data["ProgramArguments"][-1].endswith("scripts/daily_snapshot.sh")


def test_launchd_weekly_plist_parses_and_runs_saturday_1300(tmp_path: Path) -> None:
    """주간 plist 는 토요일(Weekday 6) 13:00 에 weekly_run.sh 를 돌리고 프로세스 그룹을 떼어 둔다."""
    data = _load_plist("com.youtube-trend-scout.weekly.plist", tmp_path)
    assert data["Label"] == "com.youtube-trend-scout.weekly"
    assert data["StartCalendarInterval"] == {"Weekday": 6, "Hour": 13, "Minute": 0}
    assert data["ProgramArguments"][-1].endswith("scripts/weekly_run.sh")
    assert data["AbandonProcessGroup"] is True


def test_launchd_scripts_pass_bash_syntax_check() -> None:
    """scripts/*.sh 는 모두 bash -n 을 통과한다."""
    for script in SCRIPTS:
        result = subprocess.run(["bash", "-n", str(script)], check=False, capture_output=True, text=True)
        assert result.returncode == 0, f"{script.name}: {result.stderr}"


def test_launchd_scripts_have_no_absolute_user_path() -> None:
    """스크립트와 plist 에 사용자 절대 경로가 없다(공개 저장소)."""
    for path in [*SCRIPTS, *LAUNCHD_DIR.glob("*.plist")]:
        text = path.read_text(encoding="utf-8")
        assert "/Users/" not in text, path.name


def _write_home(
    home: Path,
    token_line: str = f"VERCEL_TOKEN={FAKE_TOKEN}",
    project_name: str | None = "channel-radar",
) -> None:
    """가짜 홈: deploy.conf 와 가짜 토큰 파일을 만들고, 두 배포 폴더에 Vercel 연결 파일을 둔다.

    project_name 이 None 이면 연결 파일을 만들지 않는다.
    """
    cache = home / ".cache" / "youtube-trend-scout"
    cache.mkdir(parents=True)
    env_file = home / "fake.env"
    env_file.write_text(f"OTHER_KEY=x\n{token_line}\n", encoding="utf-8")
    (cache / "deploy.conf").write_text(f"TOKEN_ENV_FILE={env_file}\n", encoding="utf-8")
    for name in ("channel-radar", "channel-radar-preview"):
        folder = cache / name
        folder.mkdir()
        if project_name is not None:
            link = folder / ".vercel"
            link.mkdir()
            (link / "project.json").write_text(
                json.dumps({"projectId": "prj_fake", "orgId": "team_fake", "projectName": project_name}),
                encoding="utf-8",
            )


def _run_deploy_dry(home: Path) -> subprocess.CompletedProcess[str]:
    """deploy_site.sh --dry-run 을 가짜 홈으로 돌린다."""
    return subprocess.run(
        ["bash", str(ROOT / "scripts" / "deploy_site.sh"), "--dry-run"],
        check=False,
        capture_output=True,
        text=True,
        env={"HOME": str(home), "PATH": "/usr/bin:/bin"},
    )


def test_deploy_dry_run_prod_only_for_public_folder_and_hides_token(tmp_path: Path) -> None:
    """dry-run 은 --prod 를 공개 폴더 줄에만 쓰고, 토큰 값은 출력하지 않는다."""
    _write_home(tmp_path)
    result = _run_deploy_dry(tmp_path)
    assert result.returncode == 0, result.stderr
    out = result.stdout + result.stderr
    assert FAKE_TOKEN not in out
    assert "VERCEL_TOKEN=***" in out
    assert "--token" not in out
    prod_lines = [line for line in out.splitlines() if "--prod" in line]
    assert prod_lines, "공개 배포 줄이 없다"
    for line in prod_lines:
        assert "channel-radar" in line
        assert "preview" not in line


def test_deploy_dry_run_fails_without_conf(tmp_path: Path) -> None:
    """deploy.conf 가 없으면 한국어 안내와 함께 실패한다."""
    result = _run_deploy_dry(tmp_path)
    assert result.returncode != 0
    assert "배포 설정 파일이 없다" in result.stderr


def test_deploy_dry_run_fails_when_token_missing(tmp_path: Path) -> None:
    """토큰 파일에 VERCEL_TOKEN 이 없으면 실패하고 다른 값을 드러내지 않는다."""
    _write_home(tmp_path, token_line="OTHER=secret-x")
    result = _run_deploy_dry(tmp_path)
    assert result.returncode != 0
    assert "secret-x" not in result.stdout + result.stderr


def test_deploy_dry_run_fails_when_project_json_missing(tmp_path: Path) -> None:
    """배포 폴더에 .vercel/project.json 이 없으면 한국어 안내와 함께 실패한다."""
    _write_home(tmp_path, project_name=None)
    result = _run_deploy_dry(tmp_path)
    assert result.returncode != 0
    assert "Vercel 프로젝트에 연결되어 있지 않다" in result.stderr
    assert FAKE_TOKEN not in result.stdout + result.stderr


def test_deploy_dry_run_fails_when_project_name_is_wrong(tmp_path: Path) -> None:
    """projectName 이 channel-radar 가 아니면 실패한다."""
    _write_home(tmp_path, project_name="someone-else")
    result = _run_deploy_dry(tmp_path)
    assert result.returncode != 0
    assert "projectName 이 channel-radar 가 아니다" in result.stderr
    assert FAKE_TOKEN not in result.stdout + result.stderr


def test_daily_script_runs_discover_auto_after_snapshot_loop() -> None:
    """일일 스크립트는 스냅샷 루프 뒤에 `pipeline.discover --auto` 를 돌리고, 실패는 로그만 남긴다(D67)."""
    text = (ROOT / "scripts" / "daily_snapshot.sh").read_text(encoding="utf-8")
    assert '"$PY" -m pipeline.discover --auto' in text
    assert text.index("pipeline.snapshot --topic") < text.index("pipeline.discover --auto")
    assert "|| log" in text.split('"$PY" -m pipeline.discover --auto', 1)[1].split("\n", 1)[0]


def test_weekly_script_has_no_discover_step_but_keeps_deploy() -> None:
    """주간 스크립트는 발굴 단계를 빼고, 스냅샷 · 배포는 그대로 둔다(D67)."""
    text = (ROOT / "scripts" / "weekly_run.sh").read_text(encoding="utf-8")
    assert "pipeline.discover" not in text
    assert "pipeline.snapshot --topic" in text
    assert "deploy_site.sh" in text
