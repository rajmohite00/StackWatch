#!/bin/sh
# ============================================================
# start_all.sh — Single-container startup for Render Free Tier
#
# Without Redis (CELERY_BROKER_URL empty — the free-tier default):
#   only uvicorn runs. Background tasks (emails, monitor checks, alerts)
#   and the periodic schedule run INSIDE the API process
#   (see app/workers/local_runner.py). This also keeps RAM well under
#   the 512 MB free-tier limit.
#
# With Redis (CELERY_BROKER_URL set, e.g. Upstash):
#   1. celery worker — task executor     (background)
#   2. celery beat   — periodic scheduler (background)
#   3. uvicorn       — FastAPI web server (foreground)
# ============================================================

set -e

# Database: use DATABASE_URL from Render env (Supabase Postgres).
# Falls back to SQLite only if DATABASE_URL is not set.
export DATABASE_URL="${DATABASE_URL:-sqlite:////data/stackwatch.db}"
echo "[start_all] Database: $(echo "$DATABASE_URL" | cut -d: -f1)"

# Keep whatever Render provides (empty = Redis disabled).
export REDIS_URL="${REDIS_URL:-}"
export CELERY_BROKER_URL="${CELERY_BROKER_URL:-}"

if [ -n "$CELERY_BROKER_URL" ]; then
  echo "[start_all] Broker configured -> starting Celery worker + beat..."
  celery -A app.workers.celery_app worker --loglevel=info --concurrency=2 --without-heartbeat --without-gossip --without-mingle &
  celery -A app.workers.celery_app beat --loglevel=info &
else
  echo "[start_all] No broker -> background tasks run inside the API process."
fi

echo "[start_all] Starting uvicorn..."
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1 --log-level info
