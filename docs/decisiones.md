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
- [0.3] Contratos en `core/contracts/{types,ports,fakes,registry,conformance}.py`, Python puro (sin Django) — los fakes sirven en cualquier test y el registro importa settings solo si Django está configurado.
- [0.3] `LeadRepository` suma `create_manual`, `save_score`, `list_by_status`, `search`, `find_by_phone`, `stale`, `add_interaction`, `interactions` — los piden 1.I3, 1.T3, 1.D4, 2.V3 y 4.T2; así nadie lee modelos de `apps.leads`.
- [0.3] `get(lead_id)` devuelve `None` si no existe; `set_status`, `save_score` y `add_interaction` lanzan `LeadNotFound` — lectura cómoda para botones de Telegram, escritura estricta.
- [0.3] `save_score` no cambia el estado; 1.I3 hace `set_status(SUGERIDO)` aparte — operaciones ortogonales.
- [0.3] `pending_for_brief(n, now=None)` = `sugerido` + `mas_tarde` con `next_action_at` vencido, score desc — así "Más tarde (7 días)" vuelve solo al brief.
- [0.3] `generate_content` devuelve `GeneratedContent(content, model, economico)` en vez de `dict` — 3.I1 pide marcar el `Deliverable` como "modelo económico" y un dict no lo puede decir sin ensuciar el `content.json`.
- [0.3] `collect_batch` lanza `BatchNotReady` si el batch no terminó — `collect_scores` (1.I3) reintenta cada 30 min.
- [0.3] `complete` suma `system=None` opcional — 1.I1 pide prompt caching de system prompts fijos.
- [0.3] Botones del `Notifier` como filas (`list[list[Button]]`); `send`/`send_urgent` devuelven `SentMessage` — mismo formato que el teclado inline de Telegram.
- [0.3] `PersonalWriter` es un Protocol separado de `PersonalContext` — 4.P1 cierra sin escritura (4.P3); los fakes comparten instancia.
- [0.3] Se agrega el puerto `CallLog` (`record`, `recent`, `pending_callbacks`) y la dataclass `Call` — `/llamadas` (2.T2) y el brief (4.T1) no deben leer modelos de `apps.voice`.
- [0.3] `ServiceBuilder` suma `estimate_usd(kind) -> Decimal` — `/armar` (3.T1) confirma costo estimado antes de construir.
- [0.3] Registro por `settings.JARVIS_PORTS = {puerto: "ruta.dotted"}` (vacío = todo fake), instancia cacheada por proceso y validada contra el Protocol; solo el Despachante edita ese dict.
- [0.3] `normalize_phone` compara los últimos 10 dígitos (área + número) sacando 54/9/0 — best effort; el "15" de celulares viejos no se normaliza.
- [0.3] `core.notify` reexporta `Notifier`, `Button` y `get_notifier` desde contracts — un solo contrato.
