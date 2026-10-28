FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

# Sin root: uid 1000 es el usuario `ubuntu` del servidor, dueño del repo montado en /app, así
# media/ y builds/ (bind mounts) quedan escribibles.
RUN useradd --create-home --uid 1000 --shell /usr/sbin/nologin jarvis \
 && mkdir -p /app/media /app/builds /app/staticfiles \
 && chown -R jarvis:jarvis /app

COPY --chown=jarvis:jarvis . .

USER jarvis

EXPOSE 8000
CMD ["gunicorn", "core.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2"]
