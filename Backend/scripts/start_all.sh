#!/bin/sh
# ============================================================
# start_all.sh — Single-container startup for Render Free Tier
#
# Starts three processes inside one container:
#   1. uvicorn  — FastAPI web server  (foreground, PID 1 proxy)
#   2. celery worker — task executor
#   3. celery beat   — periodic scheduler
#
# All three log to stdout/stderr so Render sees them.
# If any process exits non-zero, the container restarts.
# ============================================================

set -e

# FORCE SQLite database for free tier - override .env completely
export DATABASE_URL="sqlite:////data/stackwatch.db"
export REDIS_URL=""
export CELERY_BROKER_URL=""

echo "[start_all] APP_ENV=${APP_ENV}"
echo "[start_all] DATABASE_URL=${DATABASE_URL}"

echo "[start_all] Initializing SQLite database..."
python scripts/init_sqlite_db.py || {
    echo "[start_all] ✗ Database initialization failed, aborting startup"
    exit 1
}

echo "[start_all] Starting Celery worker..."
celery -A app.workers.celery_app worker \
    --loglevel=info \
    --concurrency=2 \
    --without-heartbeat \
    --without-gossip \
    --without-mingle \
    &
WORKER_PID=$!

echo "[start_all] Starting Celery beat..."
celery -A app.workers.celery_app beat \
    --loglevel=info \
    &
BEAT_PID=$!

echo "[start_all] Starting uvicorn on port ${PORT:-8000}..."
# This runs in the foreground — container lives as long as uvicorn lives.
exec uvicorn app.main:app \
    --host 0.0.0.0 \
    --port "${PORT:-8000}" \
    --workers 1 \
    --log-level info
