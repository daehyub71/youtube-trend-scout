#!/bin/bash
# 실행 잠금 — 일일 스냅샷(daily_snapshot.sh)과 주간 실행(weekly_run.sh)이 겹치지 않게 한다.
# mkdir 은 원자적이라 잠금 폴더 하나로 잠근다. 잠근 쪽 pid 를 pid 파일에 적고,
# 그 프로세스가 이미 없으면 낡은 잠금으로 보고 치운다.
# 사용: . "$ROOT/scripts/lock.sh" 뒤에 take_run_lock <최대 대기 초> · 끝날 때 release_run_lock
# 맥 기본 bash 3.2 에서 돈다.

RUN_LOCK_DIR="${RUN_LOCK_DIR:-$HOME/.cache/youtube-trend-scout/run.lock}"

# take_run_lock <최대 대기 초>: 잠그면 0, 기다렸는데도 못 잠그면 1
take_run_lock() {
  local max="$1" waited=0 holder=""
  mkdir -p "$(dirname "$RUN_LOCK_DIR")"
  while ! mkdir "$RUN_LOCK_DIR" 2>/dev/null; do
    holder="$(cat "$RUN_LOCK_DIR/pid" 2>/dev/null || true)"
    if [ -n "$holder" ] && ! kill -0 "$holder" 2>/dev/null; then
      # 잠근 프로세스가 사라졌다 — 낡은 잠금을 치우고 다시 잡는다
      rm -rf -- "$RUN_LOCK_DIR"
      continue
    fi
    if [ "$waited" -ge "$max" ]; then
      return 1
    fi
    sleep 10
    waited=$((waited + 10))
  done
  echo "$$" > "$RUN_LOCK_DIR/pid"
  return 0
}

# release_run_lock: 내가 잡은 잠금일 때만 푼다(다른 실행의 잠금은 건드리지 않는다)
release_run_lock() {
  if [ "$(cat "$RUN_LOCK_DIR/pid" 2>/dev/null || true)" = "$$" ]; then
    rm -rf -- "$RUN_LOCK_DIR"
  fi
}
