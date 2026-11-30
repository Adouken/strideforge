FROM python:3.12-slim

LABEL org.opencontainers.image.source="https://github.com/Adouken/strideforge" \
      org.opencontainers.image.description="StrideForge adaptive running coach & Apple Watch companion"

ARG STRIDEFORGE_VERSION=1.0.0
ARG STRIDEFORGE_GIT_SHA=dev

ENV STRIDEFORGE_VERSION=${STRIDEFORGE_VERSION} \
    STRIDEFORGE_GIT_SHA=${STRIDEFORGE_GIT_SHA} \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/data \
    PORT=8090 \
    TZ=Europe/London

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    tzdata \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY backend/ /app/

RUN mkdir -p /data/backups

EXPOSE 8090

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -fsS http://localhost:8090/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8090"]
