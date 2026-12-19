#!/bin/sh
set -e
alembic upgrade head
PORT="${PORT:-8000}"
WORKERS="${WEB_CONCURRENCY:-1}"
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT}" --workers "${WORKERS}" --proxy-headers
