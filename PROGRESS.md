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
