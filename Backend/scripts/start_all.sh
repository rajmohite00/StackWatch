#!/bin/sh
# ============================================================
# start_all.sh — Single-container startup for Render Free Tier
#
# Starts three processes inside one container:
#   1. uvicorn  — FastAPI web server  (foreground, PID 1 proxy)
#   2. celery worker — task executor
#   3. celery beat   — periodic scheduler
# ============================================================

set -e

# FORCE SQLite database
export DATABASE_URL="sqlite:////data/stackwatch.db"
export REDIS_URL=""
export CELERY_BROKER_URL=""

echo "[start_all] Starting Celery worker..."
celery -A app.workers.celery_app worker --loglevel=info --concurrency=2 --without-heartbeat --without-gossip --without-mingle &

echo "[start_all] Starting Celery beat..."
celery -A app.workers.celery_app beat --loglevel=info &

echo "[start_all] Starting uvicorn..."
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1 --log-level info
