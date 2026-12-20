# zLens production image (Render, Docker runtime).
#
# Stage 1 builds the React dashboard with Node; stage 2 is the Python runtime that serves
# the API, the tracking SDK (/zlens.js) and the built dashboard from the same origin.

# ---------------------------------------------------------------- stage 1: dashboard
FROM node:24-slim AS dashboard
WORKDIR /frontend
# Install exact locked dependency versions first (cached unless package files change).
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------------------------------------------------------------- stage 2: API runtime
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
# Only the compiled dashboard is copied in (no Node, no node_modules in the final image).
COPY --from=dashboard /frontend/dist frontend/dist

# Run as an unprivileged user.
RUN useradd --create-home --uid 10001 zlens && chown -R zlens /app
USER zlens

WORKDIR /app/backend
EXPOSE 8000

# 1. Apply any pending database migrations (additive; never downgrades automatically).
# 2. Start the server. --proxy-headers makes FastAPI see the original https:// scheme
#    and client address from Render's proxy (needed for correct snippet URLs).
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
