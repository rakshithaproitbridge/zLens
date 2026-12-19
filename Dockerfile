# zLens production image (Render, Docker runtime).
#
# The React dashboard build stage is added in the next phase; for now the image
# serves the API, the tracking SDK (/zlens.js) and the API docs (/docs).

FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install dependencies first so this layer is cached when only code changes.
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt

COPY backend/ backend/
COPY sdk/ sdk/

# Run as an unprivileged user.
RUN useradd --create-home --uid 10001 zlens && chown -R zlens /app
USER zlens

WORKDIR /app/backend
EXPOSE 8000

# 1. Apply any pending database migrations (additive; never downgrades automatically).
# 2. Start the server. --proxy-headers makes FastAPI see the original https:// scheme
#    and client address from Render's proxy (needed for correct snippet URLs).
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
