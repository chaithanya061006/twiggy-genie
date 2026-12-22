FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY alembic.ini ./
COPY backend ./backend
COPY mcp_server ./mcp_server
COPY agent ./agent
COPY evals ./evals
# Local competition dataset is omitted from public builds; production reads Neon PostgreSQL.

# Default runs additive Alembic migrations then FastAPI backend; override start command for MCP service:
#   uvicorn mcp_server.server:app --host 0.0.0.0 --port ${PORT:-8001} --workers 1 --timeout-keep-alive 75
CMD ["sh", "-c", "alembic upgrade head && uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --timeout-keep-alive 75"]
