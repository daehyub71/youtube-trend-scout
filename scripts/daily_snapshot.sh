#!/bin/bash
# 매일 06:30 스냅샷 (launchd, YouTube Data API 만 — ego lite 는 쓰지 않는다).
# config/topics.json 의 주제마다 `python -m pipeline.snapshot --topic <key>` 를 돌리고, 끝나면 `pipeline.discover --auto` 를 돌린다.
# 한 주제가 실패해도 나머지는 계속 돈다. 실패가 하나라도 있으면 맥 알림 후 종료 코드 1.
# 로그: ~/.cache/youtube-trend-scout/logs/daily-YYYYMMDD.log · 실행 기록: daily-YYYYMMDD.json
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 1
PY="$ROOT/venv/bin/python"

LOG_DIR="$HOME/.cache/youtube-trend-scout/logs"
mkdir -p "$LOG_DIR"
DAY="$(date +%Y%m%d)"
LOG="$LOG_DIR/daily-$DAY.log"
RECORD="$LOG_DIR/daily-$DAY.json"
RESULTS="$(mktemp)"
trap 'rm -f -- "$RESULTS"; release_run_lock' EXIT

log() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >> "$LOG"; }
START_ISO="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

# 주간 실행과 겹치지 않게 같은 잠금을 쓴다(최대 30분 기다린다)
. "$ROOT/scripts/lock.sh"
if ! take_run_lock 1800; then
  log "잠금을 30분 기다렸지만 풀리지 않았다 — 중단"
  osascript -e 'on run argv' \
    -e 'display notification (item 1 of argv) with title "채널 레이더"' \
    -e 'end run' "채널 레이더 매일 스냅샷을 건너뜀: 다른 실행이 끝나지 않음" >> "$LOG" 2>&1
  exit 1
fi

# 저장소 설정이 있는 주제 키만 쓴다
# 맥 기본 bash 3.2 에는 mapfile 이 없어 while read 로 읽는다(12-18 첫 예약 실행 실패)
TOPICS=()
while IFS= read -r LINE; do
  [ -n "$LINE" ] && TOPICS+=("$LINE")
done < <("$PY" -c 'import json,sys; print("\n".join(json.load(open(sys.argv[1], encoding="utf-8")).keys()))' "$ROOT/config/topics.json")
if [ "${#TOPICS[@]}" -eq 0 ]; then
  log "주제 목록이 비었다 — 중단"
  exit 1
fi
log "=== 시작 $START_ISO · 주제 ${#TOPICS[*]}개 ==="

FAILED=()
for TOPIC in "${TOPICS[@]}"; do
  log "--- 주제 $TOPIC 스냅샷 ---"
  "$PY" -m pipeline.snapshot --topic "$TOPIC" >> "$LOG" 2>&1
  CODE=$?
  if [ "$CODE" -eq 0 ]; then
    STATUS="ok"
    log "주제 $TOPIC 성공"
  else
    STATUS="fail"
    FAILED+=("$TOPIC")
    log "주제 $TOPIC 실패 (종료 코드 $CODE) — 나머지 주제는 계속한다"
  fi
  printf '%s\t%s\t%s\n' "$TOPIC" "$STATUS" "$CODE" >> "$RESULTS"
done

# 스냅샷 뒤 자동 발굴(API search.list): 7일 넘게 안 돈 주제를 쿼터 여유가 있을 때만 돈다.
# 발굴 실패는 로그에만 남기고 스냅샷 성공 판정에는 넣지 않는다.
log "--- 자동 발굴 (--auto) ---"
"$PY" -m pipeline.discover --auto >> "$LOG" 2>&1 || log "자동 발굴 실패 (스냅샷 결과에는 넣지 않는다)"

END_ISO="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
"$PY" - "$RESULTS" "$RECORD" "$START_ISO" "$END_ISO" <<'PYEOF'
import json
import sys
from pathlib import Path

results_path, record_path, start, end = sys.argv[1:5]
topics = []
for line in Path(results_path).read_text(encoding="utf-8").splitlines():
    key, status, code = line.split("\t")
    topics.append({"topic": key, "status": status, "exit_code": int(code)})
record = {"started_at": start, "ended_at": end, "topics": topics}
Path(record_path).write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
PYEOF

# 30일 넘은 일일 로그·기록을 지운다
find "$LOG_DIR" -maxdepth 1 -type f \( -name 'daily-*.log' -o -name 'daily-*.json' \) -mtime +30 -delete

if [ "${#FAILED[@]}" -gt 0 ]; then
  MSG="${FAILED[*]}"
  log "=== 끝 $END_ISO (실패: $MSG) ==="
  osascript -e 'on run argv' \
    -e 'display notification (item 1 of argv) with title "채널 레이더"' \
    -e 'end run' "채널 레이더 매일 스냅샷 실패: $MSG" >> "$LOG" 2>&1 || log "알림 실패 (로그만 남긴다)"
  exit 1
fi
log "=== 끝 $END_ISO (전부 성공) ==="
exit 0
