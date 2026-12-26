# Multi-stage backend image (non-root execution)
FROM python:3.13-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build
RUN apt-get update && apt-get install -y --no-install-recommends gcc libpq-dev && rm -rf /var/lib/apt/lists/*
COPY backend/requirements/ /build/requirements/
RUN pip wheel --wheel-dir=/wheels -r /build/requirements/prod.txt

FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DJANGO_SETTINGS_MODULE=config.settings.prod

RUN groupadd -r appgroup && useradd -r -g appgroup -d /app -s /sbin/nologin appuser \
    && apt-get update && apt-get install -y --no-install-recommends libpq5 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY --from=builder /wheels /wheels
COPY backend/requirements/ /app/requirements/
RUN pip install --no-cache-dir --no-index --find-links=/wheels -r /app/requirements/prod.txt && rm -rf /wheels

COPY --chown=appuser:appgroup backend/ /app/
RUN mkdir -p /app/private_uploads /app/staticfiles && chown -R appuser:appgroup /app/private_uploads /app/staticfiles

USER appuser

EXPOSE 8000
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "60", "--access-logfile", "-"]
