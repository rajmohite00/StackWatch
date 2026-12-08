FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /build
RUN pip install --no-cache-dir uv

COPY pyproject.toml uv.lock* ./
RUN uv export --frozen --no-dev --no-hashes -o requirements.txt 2>/dev/null || \
    python -c "import tomllib, pathlib; data=tomllib.loads(pathlib.Path('pyproject.toml').read_text()); pathlib.Path('requirements.txt').write_text('\n'.join(data['project']['dependencies']))"
RUN pip wheel --no-cache-dir --wheel-dir /wheels -r requirements.txt

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/home/appuser/.local/bin:$PATH"

RUN groupadd --gid 10001 appuser && \
    useradd --uid 10001 --gid 10001 --create-home appuser

WORKDIR /app
COPY --from=builder /wheels /wheels
RUN pip install --no-cache-dir --no-index --find-links=/wheels /wheels/* && rm -rf /wheels

COPY --chown=appuser:appuser . .

# Create /data directory for SQLite database
RUN mkdir -p /data && chown -R appuser:appuser /data

# Make the all-in-one startup script executable
RUN chmod +x scripts/start_all.sh

USER 10001
EXPOSE 8000

# Start all services: uvicorn + celery worker + celery beat in one container
# Migrations will be attempted on first request (via lifespan event)
CMD ["sh", "scripts/start_all.sh"]
