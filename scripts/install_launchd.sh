#!/bin/bash
# 예약 실행(launchd) 설치 도우미 — 일일 스냅샷 (com.youtube-trend-scout.daily).
# scripts/launchd/ 의 plist 원본(__ROOT__ · __HOME__ 자리표시)을 이 저장소 경로와 홈 폴더로 채워
# ~/Library/LaunchAgents/ 에 쓰고 plutil 로 검사한 뒤 등록한다.
# 사용: scripts/install_launchd.sh install     사본 만들기 + 검사 + 등록 (다시 등록해도 안전)
#       scripts/install_launchd.sh uninstall   등록 해제 + 사본 삭제
#       scripts/install_launchd.sh status      등록 여부와 마지막 종료 코드 출력
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TARGET_DIR="$HOME/Library/LaunchAgents"
LABEL="com.youtube-trend-scout.daily"
SRC="$ROOT/scripts/launchd/$LABEL.plist"
TARGET="$TARGET_DIR/$LABEL.plist"
LOG_DIR="$HOME/.cache/youtube-trend-scout/logs"
UID_NOW="$(id -u)"

usage() {
  echo "사용: $0 install | uninstall | status" >&2
  exit 2
}

# sed 치환용으로 값의 특수 문자(\ & |)를 이스케이프한다
esc() { printf '%s' "$1" | sed -e 's/[\\&|]/\\&/g'; }

cmd_install() {
  # launchd 가 출력 파일을 열 수 있도록 로그 폴더를 먼저 만든다
  mkdir -p "$LOG_DIR" "$TARGET_DIR"
  sed -e "s|__ROOT__|$(esc "$ROOT")|g" -e "s|__HOME__|$(esc "$HOME")|g" "$SRC" > "$TARGET"
  if grep -q '__ROOT__\|__HOME__' "$TARGET"; then
    echo "자리표시가 남았다 — 설치 중단: $TARGET" >&2
    rm -f -- "$TARGET"
    exit 1
  fi
  plutil -lint "$TARGET" >/dev/null
  echo "사본 작성·검사 완료: $TARGET"
  # 이미 등록돼 있으면 먼저 내린다 (없으면 무시)
  launchctl bootout "gui/$UID_NOW/$LABEL" 2>/dev/null || true
  launchctl bootstrap "gui/$UID_NOW" "$TARGET"
  echo "등록 완료: gui/$UID_NOW/$LABEL (매일 06:30)"
}

cmd_uninstall() {
  launchctl bootout "gui/$UID_NOW/$LABEL" 2>/dev/null || echo "등록돼 있지 않았다"
  rm -f -- "$TARGET"
  echo "해제 완료: $LABEL"
}

cmd_status() {
  if launchctl print "gui/$UID_NOW/$LABEL" >/dev/null 2>&1; then
    echo "등록됨: gui/$UID_NOW/$LABEL"
    launchctl print "gui/$UID_NOW/$LABEL" | grep -E 'state =|last exit code' || true
  else
    echo "등록 안 됨: $LABEL"
  fi
  if [ -f "$TARGET" ]; then echo "사본: $TARGET"; else echo "사본 없음"; fi
  LATEST="$(ls -1t "$LOG_DIR"/daily-*.json 2>/dev/null | head -1 || true)"
  if [ -n "$LATEST" ]; then echo "최근 실행 기록: $LATEST"; fi
}

case "${1:-}" in
  install) cmd_install ;;
  uninstall) cmd_uninstall ;;
  status) cmd_status ;;
  *) usage ;;
esac
