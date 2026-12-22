#!/bin/sh
set -eu
python -m alembic upgrade head
exec python -m uvicorn backend.app.main:app --host 0.0.0.0 --port "${PORT:-10000}" --workers 1 --timeout-keep-alive 75
