# Decisiones tomadas sin Ulises

Formato: `- [id-tarea] decisión — motivo`. Revisar en bloque.

- [despachante] Django en vez de FastAPI — decisión previa de Ulises (master prompt, sección 3).
- [despachante] La rama por defecto local pasó de `master` a `main` — el master prompt usa `main`.
- [0.1] El paquete del proyecto se llama `core` (no `jarvis`) y la app Celery `jarvis` — layout pedido por el Despachante; evita un paquete extra.
- [0.1] Dependencias de test (pytest, respx, responses, freezegun) en el mismo `requirements.txt` e imagen — así `docker compose run web pytest` anda sin imagen aparte.
- [0.1] Static del admin servido con whitenoise + `WHITENOISE_USE_FINDERS=True`, sin `collectstatic` ni `STATIC_ROOT` — herramienta de 1 usuario y el código va montado como volumen.
- [0.1] Compose usa `core.settings.dev` por defecto (anda sin `.env`); producción se elige con `DJANGO_SETTINGS_MODULE=core.settings.prod` en `.env`, que exige `DJANGO_SECRET_KEY`.
- [0.1] `web` publica solo en `127.0.0.1:${WEB_PORT:-8000}`; Postgres/Redis sin puertos. El túnel (0.4) llega a `web` por la red interna.
- [0.1] Variables vacías en `.env` (`FOO=`) se tratan como ausentes y toman el default — así copiar `.env.example` tal cual no rompe nada.
- [0.1] `core.settings.test` pisa todas las claves externas con `""` — un `.env` real nunca llega a los tests.
- [0.1] Se agregaron a `.env.example` `DJANGO_SETTINGS_MODULE`, `WEB_PORT` y `POSTGRES_PASSWORD` (no estaban en la lista, pero compose los usa).
- [0.1] Worker de Celery con `--concurrency=2` — el homelab no necesita más y ahorra RAM.
- [0.1] DRF con `IsAdminUser` por defecto — un solo usuario; cada endpoint público (webhooks) lo abre explícitamente.
- [4.P4] `stt` y `tts` son contenedores FastAPI+uvicorn propios (`apps/personal/voice_local/{stt,tts}/`), definidos en `compose.voice.yml` e incluidos con `include:` desde el compose raíz — no ensucian el `requirements.txt` de Django ni chocan con otras ramas.
- [4.P4] Sin puertos publicados en el host: `web`/`worker` llegan por la red interna a `http://stt:8000` / `http://tts:8000` — varios worktrees corren en paralelo.
- [4.P4] Modelos (Whisper `small` vía Hugging Face, voz Piper `es_AR-daniela-high` de rhasspy/piper-voices v1.0.0) se descargan al volumen `voice_models` en el primer arranque — no se hornean en la imagen. `start_period` del healthcheck de 10 min por esa descarga.
- [4.P4] Whisper en CPU con `compute_type=int8` y `beam_size=5` por defecto; todo ajustable por `.env` (`WHISPER_MODEL`, `WHISPER_BEAM_SIZE`, ...). Idioma forzado `es` (sin autodetección: más rápido y no confunde con portugués).
- [4.P4] El STT recibe los bytes crudos del audio (`application/octet-stream`), no multipart — evita `python-multipart`; PyAV (incluido en faster-whisper) decodifica .ogg/opus de Telegram sin ffmpeg de sistema.
- [4.P4] `speak()` devuelve un .ogg Opus mono 48 kHz 32 kbps (`-application voip`) en un tempfile; borrarlo es responsabilidad del llamador (4.T2). Convierte ffmpeg dentro del contenedor `tts`.
- [4.P4] Voz `es_AR-daniela-high` — acento rioplatense, el más cercano a Ulises; cambiable con `PIPER_VOICE`.
- [4.P4] URLs de los servicios: `settings.STT_URL`/`TTS_URL` si existen, si no `os.environ`, si no `http://stt:8000`/`http://tts:8000` — `core/settings` no se tocó (propuesto al Despachante).
- [4.P4] Se queda `small` (no `base`): medido en CPU (Ryzen 7 7730U, 16 hilos, sin GPU, int8, beam 5) transcribe 30,4 s de audio en 6,2 s (ratio 0,20 < 0,5). Piper tarda ~7,5 s en generar esos 30 s (20 s la primera vez, en frío). Si el homelab es más lento, `manage.py voice_selftest` lo avisa.
- [4.P4] En `stt/requirements.txt` se fijan `huggingface-hub<1.0` y `requests` — huggingface-hub 1.x dejó de traer `requests` y faster-whisper 1.2 lo importa.
- [4.P4] Errores de red/HTTP de voz se levantan como `apps.personal.voice.VoiceError` — 4.T2 puede caer a respuesta de texto.
