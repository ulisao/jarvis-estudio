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
