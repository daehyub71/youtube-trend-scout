#!/bin/bash
# 예약 실행(launchd) 설치 도우미 — 일일 스냅샷(com.youtube-trend-scout.daily, 매일 06:30)과
# 주간 실행(com.youtube-trend-scout.weekly, 토 13:00).
# scripts/launchd/ 의 plist 원본(__ROOT__ · __HOME__ 자리표시)을 이 저장소 경로와 홈 폴더로 채워
# ~/Library/LaunchAgents/ 에 쓰고 plutil 로 검사한 뒤 등록한다.
# 사용: scripts/install_launchd.sh install   [daily|weekly|all]   사본 만들기 + 검사 + 등록 (다시 등록해도 안전)
#       scripts/install_launchd.sh uninstall [daily|weekly|all]   등록 해제 + 사본 삭제
#       scripts/install_launchd.sh status    [daily|weekly|all]   등록 여부와 마지막 종료 코드 출력
# 대상을 생략하면 all (둘 다)이다.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TARGET_DIR="$HOME/Library/LaunchAgents"
LOG_DIR="$HOME/.cache/youtube-trend-scout/logs"
UID_NOW="$(id -u)"

usage() {
  echo "사용: $0 install | uninstall | status [daily|weekly|all]" >&2
  exit 2
}

# sed 치환용으로 값의 특수 문자(\ & |)를 이스케이프한다
esc() { printf '%s' "$1" | sed -e 's/[\\&|]/\\&/g'; }

# 대상 종류(daily|weekly)에 따른 라벨 · 설명
label_of() { echo "com.youtube-trend-scout.$1"; }
when_of() {
  case "$1" in
    daily) echo "매일 06:30" ;;
    weekly) echo "매주 토 13:00" ;;
  esac
}

cmd_install() {
  local kind="$1" label src target
  label="$(label_of "$kind")"
  src="$ROOT/scripts/launchd/$label.plist"
  target="$TARGET_DIR/$label.plist"
  # launchd 가 출력 파일을 열 수 있도록 로그 폴더를 먼저 만든다
  mkdir -p "$LOG_DIR" "$TARGET_DIR"
  sed -e "s|__ROOT__|$(esc "$ROOT")|g" -e "s|__HOME__|$(esc "$HOME")|g" "$src" > "$target"
  if grep -q '__ROOT__\|__HOME__' "$target"; then
    echo "자리표시가 남았다 — 설치 중단: $target" >&2
    rm -f -- "$target"
    exit 1
  fi
  plutil -lint "$target" >/dev/null
  echo "사본 작성·검사 완료: $target"
  # 이미 등록돼 있으면 먼저 내린다 (없으면 무시)
  launchctl bootout "gui/$UID_NOW/$label" 2>/dev/null || true
  launchctl bootstrap "gui/$UID_NOW" "$target"
  echo "등록 완료: gui/$UID_NOW/$label ($(when_of "$kind"))"
}

cmd_uninstall() {
  local kind="$1" label target
  label="$(label_of "$kind")"
  target="$TARGET_DIR/$label.plist"
  launchctl bootout "gui/$UID_NOW/$label" 2>/dev/null || echo "등록돼 있지 않았다: $label"
  rm -f -- "$target"
  echo "해제 완료: $label"
}

cmd_status() {
  local kind="$1" label target latest
  label="$(label_of "$kind")"
  target="$TARGET_DIR/$label.plist"
  if launchctl print "gui/$UID_NOW/$label" >/dev/null 2>&1; then
    echo "등록됨: gui/$UID_NOW/$label"
    launchctl print "gui/$UID_NOW/$label" | grep -E 'state =|last exit code' || true
  else
    echo "등록 안 됨: $label"
  fi
  if [ -f "$target" ]; then echo "사본: $target"; else echo "사본 없음"; fi
  latest="$(ls -1t "$LOG_DIR"/$kind-*.json 2>/dev/null | head -1 || true)"
  if [ -n "$latest" ]; then echo "최근 실행 기록: $latest"; fi
}

# 명령 · 대상(daily|weekly|all)을 받아 해당 종류마다 실행한다
ACTION="${1:-}"
TARGET_ARG="${2:-all}"
case "$TARGET_ARG" in
  daily) KINDS="daily" ;;
  weekly) KINDS="weekly" ;;
  all) KINDS="daily weekly" ;;
  *) usage ;;
esac

case "$ACTION" in
  install|uninstall|status)
    for KIND in $KINDS; do
      "cmd_$ACTION" "$KIND"
    done
    ;;
  *) usage ;;
esac
