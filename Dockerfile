# syntax=docker/dockerfile:1
FROM mwader/static-ffmpeg:7.1 AS ffmpeg
FROM denoland/deno:bin-2.6.0 AS deno

FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 TZ=UTC
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates util-linux \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ffmpeg /ffmpeg /ffprobe /usr/local/bin/
COPY --from=deno /deno /usr/local/bin/deno

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
RUN useradd -u 1000 -m app && mkdir -p /app/data /app/tmp && chown -R app:app /app
COPY --chown=app:app app ./app
COPY --chown=app:app scripts ./scripts
RUN chmod +x scripts/entrypoint.sh scripts/backup_db.sh
USER app
EXPOSE 8080
ENTRYPOINT ["/app/scripts/entrypoint.sh"]
