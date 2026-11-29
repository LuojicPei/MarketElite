#!/usr/bin/env bash
set -Eeuo pipefail

# MarketElite Production Deploy Script (2C2G Safe Mode + 2C4G+ Standard Mode)
#
# Why this exists:
# - On 2C2G (~1.6Gi physical RAM) VPS hosts, `docker compose build` does not pass
#   per-stage `--memory` / `--cpus` bounds in BuildKit and leaves live containers
#   occupying ~400-800MiB while `next build` runs.
# - This script automatically detects host RAM (< 2600MiB => low-RAM mode),
#   rebuilds only components changed since the previous HEAD, caches backend Python
#   layers cleanly (`api` -> tagged to `worker`), and bounds frontend compilation
#   inside a `--cpus=1 --memory=1050m --memory-swap=1200m` container after safely
#   stopping live services.

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

COMPOSE_FILE="docker-compose.prod.yml"
GIT_BRANCH="${GIT_BRANCH:-main}"
NPM_REGISTRY="${NPM_REGISTRY:-https://registry.npmmirror.com}"

SKIP_PULL=false
FORCE_BACKEND=false
FORCE_FRONTEND=false
WITH_LINT=false
DROP_CACHES=true
FLUSH_DISCOVER=true
DRY_RUN=false
RAM_MODE="auto"

usage() {
  cat <<'EOF'
Usage: bash scripts/deploy_prod.sh [options]

Options:
  --skip-pull             Do not run `git pull --rebase origin main`
  --force-backend         Force rebuild of marketelite-api & marketelite-worker
  --force-frontend        Force rebuild of marketelite-frontend
  --low-ram               Force bounded 2C2G build flow (stop containers + 1050MiB limit)
  --standard-ram          Force standard build flow without stopping live containers
  --with-lint             Run full `npm run build` (including ESLint) instead of `--no-lint`
  --no-drop-caches        Skip `/proc/sys/vm/drop_caches` in low-RAM mode
  --skip-discover-flush   Do not clear Discover Redis cache keys after restart
  --dry-run               Print planned actions without executing builds or restarts
  -h, --help              Show this help text
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --skip-pull) SKIP_PULL=true ;;
    --force-backend) FORCE_BACKEND=true ;;
    --force-frontend) FORCE_FRONTEND=true ;;
    --low-ram) RAM_MODE="low" ;;
    --standard-ram) RAM_MODE="standard" ;;
    --with-lint) WITH_LINT=true ;;
    --no-drop-caches) DROP_CACHES=false ;;
    --skip-discover-flush) FLUSH_DISCOVER=false ;;
    --dry-run) DRY_RUN=true ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
  shift
done

if [[ ! -f "$COMPOSE_FILE" ]]; then
  echo "ERROR: $COMPOSE_FILE not found in $REPO_ROOT" >&2
  exit 1
fi

SUDO=""
if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
  if ! docker info >/dev/null 2>&1; then
    SUDO="sudo"
  fi
fi

cleanup_temp_build() {
  if [[ "$DRY_RUN" == "true" ]]; then
    return
  fi
  $SUDO docker rm -f me-fe-build >/dev/null 2>&1 || true
  $SUDO docker rmi -f me-fe-builder:tmp >/dev/null 2>&1 || true
}
trap cleanup_temp_build EXIT

MEM_TOTAL_MIB="$(awk '/^MemTotal:/ {print int($2/1024)}' /proc/meminfo 2>/dev/null || echo 4096)"
if [[ "$RAM_MODE" == "auto" ]]; then
  if [[ "$MEM_TOTAL_MIB" -lt 2600 ]]; then
    LOW_RAM_MODE=true
  else
    LOW_RAM_MODE=false
  fi
elif [[ "$RAM_MODE" == "low" ]]; then
  LOW_RAM_MODE=true
else
  LOW_RAM_MODE=false
fi

if [[ "$WITH_LINT" == "true" ]]; then
  NEXT_BUILD_CMD="npm run build"
else
  NEXT_BUILD_CMD="npx next build --no-lint"
fi

PREV_HEAD="$(git rev-parse HEAD 2>/dev/null || echo "")"

if [[ "$SKIP_PULL" == "false" ]]; then
  if [[ -n "$(git status --porcelain 2>/dev/null)" ]]; then
    echo "ERROR: Working tree has uncommitted changes:" >&2
    git status -s >&2
    echo "Hint: If evals/latest_report.json changed locally, run: git restore evals/latest_report.json" >&2
    exit 1
  fi
  echo "[deploy] Pulling latest changes from origin/$GIT_BRANCH..."
  if [[ "$DRY_RUN" == "false" ]]; then
    git pull --rebase origin "$GIT_BRANCH"
  fi
fi

NEW_HEAD="$(git rev-parse HEAD 2>/dev/null || echo "")"

NEED_POSTGRES=false
NEED_BACKEND="$FORCE_BACKEND"
NEED_FRONTEND="$FORCE_FRONTEND"

if ! $SUDO docker image inspect marketelite-api:latest >/dev/null 2>&1; then
  NEED_BACKEND=true
fi
if ! $SUDO docker image inspect marketelite-frontend:latest >/dev/null 2>&1; then
  NEED_FRONTEND=true
fi

CHANGED_FILES=""
if [[ -n "$PREV_HEAD" && -n "$NEW_HEAD" && "$PREV_HEAD" != "$NEW_HEAD" ]]; then
  CHANGED_FILES="$(git diff --name-only "$PREV_HEAD" "$NEW_HEAD" || true)"
  if echo "$CHANGED_FILES" | grep -qE '^(backend/|docker-compose\.prod\.yml$)'; then
    NEED_BACKEND=true
  fi
  if echo "$CHANGED_FILES" | grep -qE '^(frontend/|docker-compose\.prod\.yml$)'; then
    NEED_FRONTEND=true
  fi
  if echo "$CHANGED_FILES" | grep -qE '^infra/postgres/'; then
    NEED_POSTGRES=true
  fi
fi

echo "[deploy] Host MemTotal=${MEM_TOTAL_MIB}MiB | low_ram_mode=$LOW_RAM_MODE | backend=$NEED_BACKEND | frontend=$NEED_FRONTEND | postgres=$NEED_POSTGRES"

if [[ "$NEED_BACKEND" == "false" && "$NEED_FRONTEND" == "false" && "$NEED_POSTGRES" == "false" ]]; then
  echo "[deploy] No component rebuild needed (if you pulled manually earlier, pass --force-backend / --force-frontend)."
fi

if [[ "$DRY_RUN" == "true" ]]; then
  echo "[dry-run] Would execute compose/build steps and verify /health + DQ checks."
  exit 0
fi

if [[ "$NEED_POSTGRES" == "true" ]]; then
  echo "[deploy] Rebuilding postgres image..."
  $SUDO docker compose -f "$COMPOSE_FILE" build postgres
fi

if [[ "$NEED_BACKEND" == "true" ]]; then
  PYPROJECT_CHANGED=false
  if echo "$CHANGED_FILES" | grep -qE '^backend/pyproject\.toml$'; then
    PYPROJECT_CHANGED=true
  fi
  if [[ "$LOW_RAM_MODE" == "true" && "$PYPROJECT_CHANGED" == "true" ]]; then
    echo "[deploy] pyproject.toml changed on low-RAM host; stopping api/worker/frontend before pip install..."
    $SUDO docker compose -f "$COMPOSE_FILE" stop api worker frontend || true
  fi
  echo "[deploy] Building marketelite-api:latest (shared with worker)..."
  $SUDO docker build -t marketelite-api:latest ./backend
  $SUDO docker tag marketelite-api:latest marketelite-worker:latest
fi

if [[ "$NEED_FRONTEND" == "true" ]]; then
  if [[ "$LOW_RAM_MODE" == "true" ]]; then
    echo "[deploy] Stopping all containers to reclaim physical RAM for bounded frontend build..."
    $SUDO docker compose -f "$COMPOSE_FILE" stop
    if [[ "$DROP_CACHES" == "true" ]]; then
      $SUDO sh -c 'sync && echo 3 > /proc/sys/vm/drop_caches'
    fi
    free -h || true

    $SUDO docker rm -f me-fe-build >/dev/null 2>&1 || true
    echo "[deploy] Building frontend inside bounded container (--cpus=1 --memory=1050m --memory-swap=1200m)..."
    $SUDO docker run --name me-fe-build \
      --cpus=1 \
      --memory=1050m \
      --memory-swap=1200m \
      -e NEXT_PUBLIC_API_BASE_URL="" \
      -e NEXT_TELEMETRY_DISABLED=1 \
      -e NODE_OPTIONS="--max-old-space-size=450" \
      -e NPM_REGISTRY="$NPM_REGISTRY" \
      -e NEXT_BUILD_CMD="$NEXT_BUILD_CMD" \
      -v "$REPO_ROOT/frontend:/src:ro" \
      node:24-alpine \
      sh -c 'set -e; mkdir -p /app && tar -C /src --exclude=node_modules --exclude=.next -cf - . | tar -C /app -xf - && cd /app && npm config set registry "$NPM_REGISTRY" && (npm ci --no-audit --no-fund || npm install --no-audit --no-fund) && sh -c "$NEXT_BUILD_CMD"'

    $SUDO docker commit me-fe-build me-fe-builder:tmp >/dev/null
    $SUDO docker rm -f me-fe-build >/dev/null

    echo "[deploy] Packaging lightweight runtime marketelite-frontend:latest image..."
    printf 'FROM node:24-alpine\nWORKDIR /app\nENV NODE_ENV=production \\\n    NEXT_TELEMETRY_DISABLED=1\nCOPY --from=me-fe-builder:tmp /app/.next/standalone ./\nCOPY --from=me-fe-builder:tmp /app/.next/static ./.next/static\nCOPY --from=me-fe-builder:tmp /app/public ./public\nEXPOSE 3000\nCMD ["node", "server.js"]\n' | $SUDO docker build -t marketelite-frontend:latest -
    $SUDO docker rmi -f me-fe-builder:tmp >/dev/null || true
  else
    echo "[deploy] Building marketelite-frontend:latest in standard mode..."
    $SUDO docker build \
      --build-arg NEXT_PUBLIC_API_BASE_URL="" \
      --build-arg NEXT_BUILD_CMD="$NEXT_BUILD_CMD" \
      -t marketelite-frontend:latest ./frontend
  fi
fi

echo "[deploy] Starting production stack with --no-build..."
$SUDO docker compose -f "$COMPOSE_FILE" up -d --no-build --remove-orphans

if [[ "$FLUSH_DISCOVER" == "true" && ( "$NEED_BACKEND" == "true" || "$NEED_FRONTEND" == "true" ) ]]; then
  $SUDO docker exec marketelite-prod-redis redis-cli DEL marketelite:news:discover:v10 marketelite:news:discover:cooldown:v10 >/dev/null 2>&1 || true
fi

echo "[deploy] Waiting for API healthcheck..."
API_READY=false
for _ in $(seq 1 20); do
  if $SUDO docker exec marketelite-prod-api python -c "import sys, httpx; r = httpx.get('http://localhost:8100/health', timeout=4); sys.exit(0 if r.status_code == 200 and r.json().get('status') == 'ok' else 1)" >/dev/null 2>&1; then
    API_READY=true
    break
  fi
  sleep 3
done

$SUDO docker compose -f "$COMPOSE_FILE" ps

if [[ "$API_READY" != "true" ]]; then
  echo "ERROR: API failed to report /health status=ok within 60s" >&2
  exit 1
fi

echo "[deploy] Running post-deploy health & DataOps DQ verification..."
$SUDO docker exec marketelite-prod-api python -c "import httpx; print('health:', httpx.get('http://localhost:8100/health', timeout=8).json()['status']); print('dq:', httpx.get('http://localhost:8100/api/dataplatform/overview', timeout=20).json()['quality'])"
