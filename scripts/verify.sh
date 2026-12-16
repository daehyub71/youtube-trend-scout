#!/usr/bin/env bash
# 검증 스크립트: ruff → mypy → pytest (web 단계는 web/ 가 생기면 활성화).
# 단계마다 PASS/FAIL 한 줄만 출력하고, 자세한 출력은 .verify/<단계>.log 에 남긴다.
set -u

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 1

# 가상환경을 켠다 (없으면 바로 실패)
if [ ! -f "$ROOT/venv/bin/activate" ]; then
    echo "FAIL setup (venv 없음: python3.13 -m venv venv 후 pip install -r requirements-dev.txt)"
    exit 1
fi
# shellcheck disable=SC1091
source "$ROOT/venv/bin/activate"

LOG_DIR="$ROOT/.verify"
mkdir -p "$LOG_DIR"

FAILED=()

# run_step <단계> <명령...> : 성공하면 PASS, 실패하면 FAIL 을 찍고 로그를 남긴다.
run_step() {
    local name="$1"
    shift
    if "$@" >"$LOG_DIR/$name.log" 2>&1; then
        echo "PASS $name"
    else
        echo "FAIL $name"
        FAILED+=("$name")
    fi
}

# 1. 린트
run_step ruff ruff check .

# 2. 타입 체크 (대상은 pyproject.toml 의 mypy files=pipeline)
run_step mypy mypy

# 3. 테스트
run_step pytest pytest tests/ -q

# 3-1. 실제 채널 흔적 검사 (저장소에 올라갈 파일)
run_step leaks python scripts/check_leaks.py

# 4. web/ 단계 — 가짜 자료(fixture)로 lint · test · build (실제 자료 빌드는 배포 때)
if [ -d "$ROOT/web/node_modules" ]; then
    run_step web-lint bash -c "cd '$ROOT/web' && SITE_DATA=fixture npm run lint"
    run_step web-test bash -c "cd '$ROOT/web' && npm test"
    run_step web-build bash -c "cd '$ROOT/web' && SITE_DATA=fixture npm run build"
else
    echo "SKIP web (web/node_modules 없음: cd web && npm install)"
fi

if [ ${#FAILED[@]} -gt 0 ]; then
    echo "실패: ${FAILED[*]} — 자세한 출력은 $LOG_DIR/<단계>.log"
    exit 1
fi
exit 0
