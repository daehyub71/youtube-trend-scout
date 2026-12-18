#!/bin/bash
# 주간 실행 (토 13:00, launchd) — 주제마다 발굴(ego lite 화면 읽기) → 스냅샷 → 사이트 배포.
# 1) 잠금(daily 와 겹치지 않게, 최대 30분 대기) 2) 저장소 pipeline/ · config/ · web/ · scripts/ 에 커밋 안 된 수정이 있으면
#    작업 중일 수 있으니 건너뛴다 3) 발굴이 한 주제도 안 되면 배포를 건너뛴다.
# 실패가 하나라도 있으면 맥 알림 후 종료 코드 1. 로그: logs/weekly-YYYYMMDD.log · 기록: weekly-YYYYMMDD.json
# 요약(영상 한 줄 요약 · summaries.py)은 넣지 않는다 — 매번 전부 다시 만들어 주간 실행에 맞지 않는다.
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 1
PY="$ROOT/venv/bin/python"

# launchd 는 셸 프로필을 읽지 않으므로 npx · node 가 있는 곳을 PATH 에 더한다(nvm · Homebrew)
for D in "$HOME"/.nvm/versions/node/*/bin /opt/homebrew/bin /usr/local/bin; do
  if [ -d "$D" ]; then PATH="$D:$PATH"; fi
done
export PATH

LOG_DIR="$HOME/.cache/youtube-trend-scout/logs"
mkdir -p "$LOG_DIR"
DAY="$(date +%Y%m%d)"
LOG="$LOG_DIR/weekly-$DAY.log"
RECORD="$LOG_DIR/weekly-$DAY.json"
RESULTS="$(mktemp)"
trap 'rm -f -- "$RESULTS"; release_run_lock' EXIT

log() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >> "$LOG"; }
notify() {
  osascript -e 'on run argv' \
    -e 'display notification (item 1 of argv) with title "채널 레이더"' \
    -e 'end run' "$1" >> "$LOG" 2>&1 || log "알림 실패 (로그만 남긴다)"
}

# 잠금 (daily_snapshot.sh 와 같은 잠금)
. "$ROOT/scripts/lock.sh"
if ! take_run_lock 1800; then
  log "잠금을 30분 기다렸지만 풀리지 않았다 — 중단"
  notify "채널 레이더 주간 실행을 건너뜀: 다른 실행이 끝나지 않음"
  exit 1
fi

START_ISO="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
log "=== 시작 $START_ISO ==="

# 작업 중 변경 검사: 추적 파일 중 pipeline/ · config/ 에 커밋 안 된 수정이 있으면 건너뛴다
# 추적 · 새(untracked) 파일 모두 센다(gitignore 된 경로는 porcelain 이 내지 않는다). git 오류면 건너뛴다.
DIRTY_OUT="$(git -C "$ROOT" status --porcelain -- pipeline config web scripts 2>/dev/null)" || {
  log "git 상태 확인 실패 — 건너뜀"
  exit 0
}
DIRTY_COUNT="$(printf '%s' "$DIRTY_OUT" | grep -c . || true)"
if [ "${DIRTY_COUNT:-0}" -gt 0 ]; then
  log "작업 중 변경이 있어 건너뜀 (pipeline/ · config/ · web/ · scripts/ 커밋 안 된 변경 ${DIRTY_COUNT}건)"
  notify "채널 레이더 주간 실행을 건너뜀: 작업 중 변경이 있다"
  exit 0
fi

# 저장소 설정이 있는 주제 키만 쓴다 (bash 3.2: mapfile 없이 while read)
TOPICS=()
while IFS= read -r LINE; do
  [ -n "$LINE" ] && TOPICS+=("$LINE")
done < <("$PY" -c 'import json,sys; print("\n".join(json.load(open(sys.argv[1], encoding="utf-8")).keys()))' "$ROOT/config/topics.json")
if [ "${#TOPICS[@]}" -eq 0 ]; then
  log "주제 목록이 비었다 — 중단"
  notify "채널 레이더 주간 실행 실패: 주제 목록이 비었다"
  exit 1
fi

FAILED=()
DISCOVER_OK=0

# run_step NAME 명령...: 명령을 로그에 붙이고 결과를 RESULTS 에 한 줄 남긴다
run_step() {
  local name="$1" start code status end
  shift
  start="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  log "--- $name 시작 ---"
  "$@" >> "$LOG" 2>&1
  code=$?
  end="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  if [ "$code" -eq 0 ]; then
    status="ok"
    log "$name 성공"
  else
    status="fail"
    FAILED+=("$name")
    log "$name 실패 (종료 코드 $code) — 다음 단계는 계속한다"
  fi
  printf '%s\t%s\t%s\t%s\t%s\n' "$name" "$status" "$code" "$start" "$end" >> "$RESULTS"
  return "$code"
}

# a. 주제마다 발굴 → 스냅샷 (발굴이 실패해도 스냅샷은 돈다)
for TOPIC in "${TOPICS[@]}"; do
  if run_step "발굴 $TOPIC" "$PY" -m pipeline.discover --topic "$TOPIC"; then
    DISCOVER_OK=$((DISCOVER_OK + 1))
  fi
  run_step "스냅샷 $TOPIC" "$PY" -m pipeline.snapshot --topic "$TOPIC"
done

# b. 배포 (발굴이 한 주제도 안 됐으면 건너뛴다)
if [ "$DISCOVER_OK" -eq 0 ]; then
  log "발굴이 모두 실패해 배포를 건너뜀"
  printf '%s\t%s\t%s\t%s\t%s\n' "배포" "skip" "0" "$START_ISO" "$START_ISO" >> "$RESULTS"
else
  run_step "배포" bash "$ROOT/scripts/deploy_site.sh"
fi

END_ISO="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

# c. 기록 · 오래된 로그 정리 (60일)
"$PY" - "$RESULTS" "$RECORD" "$START_ISO" "$END_ISO" <<'PYEOF'
import json
import sys
from pathlib import Path

results_path, record_path, start, end = sys.argv[1:5]
steps = []
for line in Path(results_path).read_text(encoding="utf-8").splitlines():
    name, status, code, s, e = line.split("\t")
    steps.append({"step": name, "status": status, "exit_code": int(code), "started_at": s, "ended_at": e})
record = {"started_at": start, "ended_at": end, "steps": steps}
Path(record_path).write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
PYEOF
find "$LOG_DIR" -maxdepth 1 -type f \( -name 'weekly-*.log' -o -name 'weekly-*.json' \) -mtime +60 -delete

if [ "${#FAILED[@]}" -gt 0 ]; then
  log "=== 끝 $END_ISO (실패: ${FAILED[*]}) ==="
  notify "채널 레이더 주간 실행 실패: ${FAILED[*]}"
  exit 1
fi
log "=== 끝 $END_ISO (전부 성공) ==="
exit 0
