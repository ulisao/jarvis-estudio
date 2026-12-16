FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Las dependencias de tests van por defecto (`docker compose run web pytest`); con
# INSTALL_DEV=false (build arg, desde el .env) la imagen queda solo con lo de runtime.
# ffmpeg: edición de videos del agente de marketing (cortes, 9:16, subtítulos quemados).
# postgresql-client: pg_dump del backup diario a Drive (core/backup.py); tiene que ser >= a la versión de Postgres.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg postgresql-client \
 && rm -rf /var/lib/apt/lists/*

ARG INSTALL_DEV=true
COPY requirements.txt requirements-dev.txt ./
RUN if [ "$INSTALL_DEV" = "true" ]; then pip install -r requirements-dev.txt; else pip install -r requirements.txt; fi

# Sin root: uid 1000 es el usuario `ubuntu` del servidor, dueño del repo montado en /app, así
# media/ (bind mount) quedan escribibles. /var/lib/celerybeat es el volumen de la beat:
# un volumen nuevo toma el dueño de la carpeta de la imagen. /home/jarvis/.cache es el volumen
# `modelos` (Whisper, Piper): se bajan una vez y sobreviven a los rebuilds.
RUN useradd --create-home --uid 1000 --shell /usr/sbin/nologin jarvis \
 && mkdir -p /app/media /app/staticfiles /var/lib/celerybeat /home/jarvis/.cache/jarvis \
 && chown -R jarvis:jarvis /app /var/lib/celerybeat /home/jarvis/.cache

COPY --chown=jarvis:jarvis . .

USER jarvis

EXPOSE 8000
CMD ["gunicorn", "core.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2"]
