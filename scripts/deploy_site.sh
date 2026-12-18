#!/bin/bash
# 채널 레이더 사이트 배포 — 공개 폴더(--prod)와 미리보기 폴더(--prod 없음, 별칭 연결)를 나눠 배포한다.
# 순서: 공개 자료 만들기 → 공개 빌드 → 순위 키 검사 → 공개 폴더 → 공개 배포(--prod)
#       → 미리보기 자료 만들기 → 미리보기 빌드 → 미리보기 폴더 → 미리보기 배포 → 별칭 연결
# 사용: scripts/deploy_site.sh [--dry-run]
#   --dry-run  실행할 단계만 보여 준다. 아무것도 만들지 · 배포하지 · 별칭을 바꾸지 않는다(토큰은 ***).
# 설정: ~/.cache/youtube-trend-scout/deploy.conf
#   TOKEN_ENV_FILE=<VERCEL_TOKEN 이 든 파일 경로>      (필수)
#   NEXT_PUBLIC_REQUEST_URL=… · NEXT_PUBLIC_TURNSTILE_SITE_KEY=…  (있으면 두 빌드에 넘긴다)
# 토큰 값은 어디에도 출력하지 않는다. set -x 를 쓰지 않는다.
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="$ROOT/venv/bin/python"
CACHE="$HOME/.cache/youtube-trend-scout"
CONF="$CACHE/deploy.conf"
SITE_DIR="$CACHE/site"
PREVIEW_SITE_DIR="$CACHE/site-preview"
PUBLIC_DIR="$CACHE/channel-radar"
PREVIEW_DIR="$CACHE/channel-radar-preview"
PREVIEW_ALIAS="channel-radar-scout-dash.vercel.app"

DRY=0
case "${1:-}" in
  --dry-run) DRY=1 ;;
  "") ;;
  *) echo "사용: $0 [--dry-run]" >&2; exit 2 ;;
esac

die() { echo "중단: $*" >&2; exit 1; }

# conf_value NAME: deploy.conf 에서 NAME= 뒤의 값을 준다(없으면 빈 값)
conf_value() { grep -E "^$1=" "$CONF" 2>/dev/null | tail -1 | cut -d= -f2- || true; }

# read_token FILE: VERCEL_TOKEN 값만 표준 출력에 쓴다(없으면 실패, 값은 출력하지 않는다)
read_token() {
  python3 - "$1" <<'PYEOF'
import sys
from pathlib import Path

for raw in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
    line = raw.strip()
    if line.startswith("export "):
        line = line[len("export "):].lstrip()
    if line.startswith("VERCEL_TOKEN="):
        value = line.split("=", 1)[1].strip().strip('"').strip("'")
        if value:
            sys.stdout.write(value)
            sys.exit(0)
sys.exit(1)
PYEOF
}

if [ ! -f "$CONF" ]; then
  die "배포 설정 파일이 없다 ($CONF). TOKEN_ENV_FILE 을 적은 deploy.conf 를 먼저 준비한다"
fi
ENV_FILE="$(conf_value TOKEN_ENV_FILE)"
case "$ENV_FILE" in "~/"*) ENV_FILE="$HOME/${ENV_FILE#~/}" ;; esac
if [ -z "$ENV_FILE" ] || [ ! -f "$ENV_FILE" ]; then
  die "deploy.conf 의 TOKEN_ENV_FILE 이 없거나 파일이 없다"
fi
TOKEN="$(read_token "$ENV_FILE")" || die "토큰 파일에서 VERCEL_TOKEN 을 찾지 못했다"

# 두 빌드에 넘길 공개 설정 값(있을 때만)
for NAME in NEXT_PUBLIC_REQUEST_URL NEXT_PUBLIC_TURNSTILE_SITE_KEY; do
  VALUE="$(conf_value "$NAME")"
  if [ -n "$VALUE" ]; then export "$NAME=$VALUE"; fi
done

# 실행 또는 (--dry-run 이면) 표시만
step() {
  local label="$1"; shift
  echo "== $label"
  if [ "$DRY" = 1 ]; then
    echo "[dry-run] $*"
    return 0
  fi
  "$@"
}

# build_site DATA_DIR: 자료 폴더를 넣고 web/ 을 정적 빌드한다
build_site() {
  local data="$1"
  if [ "$DRY" = 1 ]; then
    echo "[dry-run] (cd $ROOT/web && SITE_DATA_DIR=$data npm run build)"
    return 0
  fi
  (cd "$ROOT/web" && SITE_DATA_DIR="$data" npm run build)
}

# check_vercel_link DIR: DIR/.vercel/project.json 이 있고 projectName 이 channel-radar 인지 본다.
# 아니면 중단한다(연결 없는 폴더를 만들거나 엉뚱한 프로젝트로 배포하지 않는다). 토큰은 다루지 않는다.
check_vercel_link() {
  local dir="$1"
  if [ ! -f "$dir/.vercel/project.json" ]; then
    die "배포 폴더가 Vercel 프로젝트에 연결되어 있지 않다 ($dir/.vercel/project.json 없음) — 폴더를 만들지 않았다"
  fi
  local name
  name="$(python3 - "$dir/.vercel/project.json" <<'PYEOF' 2>/dev/null
import json
import sys
from pathlib import Path

try:
    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
except (OSError, ValueError):
    sys.exit(1)
if not isinstance(data, dict):
    sys.exit(1)
sys.stdout.write(str(data.get("projectName", "")))
PYEOF
)" || die "배포 폴더의 .vercel/project.json 을 읽지 못했다 ($dir)"
  if [ "$name" != "channel-radar" ]; then
    die "배포 폴더의 Vercel projectName 이 channel-radar 가 아니다 ($dir) — 배포하지 않았다"
  fi
}

# check_no_rank: 공개 자료 · 빌드 결과에 순위 키가 있으면 실패한다.
# 자료의 site.json 이 ranking_public=false 여야 한다(없거나 true · 읽기 실패면 중단 — 가짜 자료 배포 방지).
# grep 오류(종료 코드 2)는 통과로 치지 않는다(닫힌 쪽으로 실패).
check_no_rank() {
  local keys pattern hits code
  if [ "$DRY" = 1 ]; then
    echo "[dry-run] 순위 키 검사: $SITE_DIR/site.json(ranking_public=false) · $SITE_DIR · $ROOT/web/out (RANKING_ONLY_KEYS)"
    return 0
  fi
  if ! python3 - "$SITE_DIR/site.json" <<'PYEOF'
import json
import sys
from pathlib import Path

try:
    data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
except (OSError, ValueError):
    sys.exit(1)
sys.exit(0 if isinstance(data, dict) and data.get("ranking_public") is False else 1)
PYEOF
  then
    die "$SITE_DIR/site.json 이 없거나 ranking_public 이 false 가 아니다 — 배포하지 않았다"
  fi
  # RANKING_ONLY_KEYS 를 모듈에서 읽는다(목록을 여기에 따로 적지 않는다)
  keys="$("$PY" -c 'import sys; sys.path.insert(0, sys.argv[1]); from pipeline.site_schema import RANKING_ONLY_KEYS; print("|".join(sorted(RANKING_ONLY_KEYS)))' "$ROOT")" \
    || die "RANKING_ONLY_KEYS 를 읽지 못했다 — 배포하지 않았다"
  if [ -z "$keys" ]; then
    die "RANKING_ONLY_KEYS 가 비었다 — 배포하지 않았다"
  fi
  pattern='\\?"('"$keys"')\\?"[[:space:]]*:'
  hits="$(grep -rlE "$pattern" "$SITE_DIR" "$ROOT/web/out" 2>/dev/null)"
  code=$?
  if [ "$code" -eq 0 ]; then
    echo "$hits" >&2
    die "공개 자료 또는 빌드 결과에 순위 키가 있다 — 배포하지 않았다"
  fi
  if [ "$code" -ne 1 ]; then
    die "순위 키 검사(grep)가 오류로 끝났다(종료 코드 $code) — 배포하지 않았다"
  fi
  return 0
}

# sync_out DEST: 빌드 결과를 배포 폴더로 옮긴다(vercel 연결 파일은 지키고 지운다).
# 연결된 폴더가 아니면 rsync 전에 중단한다(mkdir 로 빈 폴더를 만들지 않는다).
sync_out() {
  local dest="$1"
  check_vercel_link "$dest"
  if [ "$DRY" = 1 ]; then
    echo "[dry-run] rsync -a --delete --exclude .vercel --exclude vercel.json $ROOT/web/out/ $dest/"
    return 0
  fi
  rsync -a --delete --exclude .vercel --exclude vercel.json "$ROOT/web/out/" "$dest/"
}

# vercel_deploy DIR PROD(0|1): DIR 에서 배포한다. 배포 주소는 DEPLOY_URL 에 남긴다.
DEPLOY_URL=""
vercel_deploy() {
  local dir="$1" prod="$2" flags out code
  # 가드: --prod 는 공개 폴더에서만, 미리보기 폴더 경로로는 절대 쓰지 않는다
  if [ "$prod" = "1" ] && [ "$dir" != "$PUBLIC_DIR" ]; then
    die "--prod 배포는 공개 폴더에서만 한다 (요청한 폴더: 미리보기 또는 다른 경로)"
  fi
  if [ "$prod" = "0" ] && [ "$dir" = "$PUBLIC_DIR" ]; then
    die "공개 폴더는 --prod 로만 배포한다"
  fi
  check_vercel_link "$dir"
  flags="--yes --archive=tgz"
  if [ "$prod" = "1" ]; then flags="--prod $flags"; fi
  if [ "$DRY" = 1 ]; then
    echo "[dry-run] $dir 에서: VERCEL_TOKEN=*** npx vercel deploy $flags"
    return 0
  fi
  # shellcheck disable=SC2086
  out="$(cd "$dir" && VERCEL_TOKEN="$TOKEN" npx vercel deploy $flags 2>&1)"
  code=$?
  echo "$out"
  if [ "$code" -ne 0 ]; then
    return "$code"
  fi
  DEPLOY_URL="$(printf '%s\n' "$out" | grep -oE 'https://[^ ]+\.vercel\.app' | tail -1 || true)"
  return 0
}

echo "=== 사이트 배포 시작 $(date '+%Y-%m-%d %H:%M:%S')$([ "$DRY" = 1 ] && echo ' (dry-run)') ==="

# 1. 공개 자료 · 빌드 · 검사 · 배포
step "공개 자료 만들기" "$PY" -m pipeline.export_site || die "공개 자료 만들기 실패"
build_site "$SITE_DIR" || die "공개 빌드 실패"
if ! check_no_rank; then
  die "공개 자료 또는 빌드 결과에 순위 키가 있다 — 배포하지 않았다"
fi
sync_out "$PUBLIC_DIR" || die "공개 폴더 복사 실패"
vercel_deploy "$PUBLIC_DIR" 1 || die "공개 사이트 배포(--prod) 실패"

# 2. 미리보기 자료 · 빌드 · 배포 (순위 켬, --prod 없음, 별칭 연결)
step "미리보기 자료 만들기" "$PY" -m pipeline.export_site --ranked-preview || die "미리보기 자료 만들기 실패"
build_site "$PREVIEW_SITE_DIR" || die "미리보기 빌드 실패"
sync_out "$PREVIEW_DIR" || die "미리보기 폴더 복사 실패"
vercel_deploy "$PREVIEW_DIR" 0 || die "미리보기 배포 실패"
if [ "$DRY" = 1 ]; then
  echo "[dry-run] (cd $PREVIEW_DIR && VERCEL_TOKEN=*** npx vercel alias set <배포 주소> $PREVIEW_ALIAS)"
  echo "=== dry-run 끝 — 아무것도 실행하지 않았다 ==="
  exit 0
fi
if [ -z "$DEPLOY_URL" ]; then
  die "미리보기 배포 주소를 찾지 못했다 — 별칭을 바꾸지 않았다"
fi
(cd "$PREVIEW_DIR" && VERCEL_TOKEN="$TOKEN" npx vercel alias set "$DEPLOY_URL" "$PREVIEW_ALIAS") \
  || die "미리보기 별칭 연결 실패"
echo "=== 배포 끝: 공개 폴더 --prod · 미리보기 별칭 $PREVIEW_ALIAS ==="
exit 0
