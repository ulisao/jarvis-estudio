# Progreso — Jarvis del Estudio

Lo mantiene el Despachante. Una entrada de 3–5 líneas por tarea.

## Fase 0 — Fundaciones

### 0.1 Esqueleto y compose — hecha (`fase0/arquitecto/0.1`)
- Django 5.2 con paquete `core/` (settings base/dev/prod/test), 6 apps vacías en `apps/`, compose con web/worker/beat/postgres/redis.
- `core.settings.test`: SQLite en memoria + Celery eager + claves externas vacías; tests con `docker compose run --rm --no-deps web pytest` (20 en verde).
- Verificado `docker compose up -d --wait` con los 5 servicios sanos y `/admin/login/` 200.
- Asumido: whitenoise para estáticos, DRF `IsAdminUser` por defecto, `web` solo en 127.0.0.1. Ver `docs/decisiones.md` [0.1].

## Fase 1 — Prospector + brief

## Fase 2 — Voz web

## Fase 3 — Fábrica de servicios

## Fase 4 — Asistente personal

### 4.P4 Voz local — hecha (`fase4/personal/4.P4`)
- Servicios `stt` (faster-whisper `small`, es, CPU) y `tts` (Piper `es_AR-daniela-high` + ffmpeg → .ogg Opus) en `apps/personal/voice_local/compose.voice.yml`, incluido desde `docker-compose.yml`.
- `apps/personal/voice.py`: `transcribe(path) -> str`, `speak(text) -> ogg_path`, `VoiceError`; comando `manage.py voice_selftest`. 18 tests con respx.
- Medido en la máquina de desarrollo (Ryzen 7 7730U, sin GPU): 30 s de audio transcritos en 6,2 s → queda `small`.
- Fuera: `STT_URL`/`TTS_URL` no están en `core/settings` (el código cae al entorno con el mismo default); `stt`/`tts` no están en `depends_on` del worker.
