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
- [3.F1] Landing con Next.js 16 App Router + `output: "export"`, CSS global propio, sin librerías de UI ni imágenes — lo más chico que cumple el doc y ayuda a Lighthouse.
- [3.F1] Contenido: `CONTENT_PATH` > `content.json` > `content.example.json` con AVISO — desarrollo sin pasos extra; 3.F4 siempre escribe `content.json`. `content.json` va en `.gitignore` de la plantilla.
- [3.F1] Schema JSON draft-07 (lo validan igual ajv y `jsonschema` de Python), `additionalProperties: false` para atrapar errores de tipeo de la IA; `ajv` va en `dependencies` (lo usa el build).
- [3.F1] `[COMPLETAR]` se admite en todo texto, `whatsapp` y colores (se resalta en amarillo en el preview); no se admite en reseñas: una reseña sin completar no se publica.
- [3.F1] Formato base común con 3.F2 = `version, nombre, rubro, eslogan, direccion, localidad, whatsapp, horarios[{dias,horas}], servicios[{titulo,descripcion,precio?}]`, documentado en `templates_repo/README.md`.
- [3.F1] Colores que no llegan a contraste AA se oscurecen automáticamente — cualquier color del cliente mantiene accesibilidad > 90.
- [3.F1] Test pytest con `jsonschema` queda en skip (no está en `requirements.txt`); se probó a mano con jsonschema 4.x y valida igual que ajv.
