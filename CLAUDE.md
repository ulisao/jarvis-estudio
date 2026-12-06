# Jarvis del Estudio

Herramienta interna de un solo usuario (Ulises). Prospector de leads, asistente
personal y consultas de clientes desde la web del estudio (`sitio/`), con plan de
trabajo por consulta. De cara al usuario el asistente se llama **Ulisao**. La voz
(Vapi) y la fábrica de servicios se eliminaron el 2026-11-08. Spec y tareas en
`docs/fases/` (solo lectura). Presupuesto de producción: **USD 10/mes**; todo gasto
de API pasa por `core.costs`.

**Antes de hacer nada, leé [`docs/CONTEXTO.md`](docs/CONTEXTO.md):** estado actual,
decisiones tomadas en chats (voz y fábrica eliminadas, deploy en Oracle, presupuesto)
y qué sigue. Las conversaciones previas no se conservan; si se decide algo nuevo,
anotalo ahí y en `docs/decisiones.md`.

## Stack

Django 5 (el Django Admin es el CRM; sin DRF) · Celery + Redis + beat · Postgres 16 ·
Anthropic SDK (`claude-haiku-4-5` por defecto, `claude-sonnet-5` solo en los planes de trabajo de Consultas y los guiones de marketing) ·
python-telegram-bot (webhook, opcional desde 2026-12: los avisos van al panel, `/panel/avisos/`) · pytest + pytest-django,
respx/responses para mockear HTTP, freezegun. Corre en un VPS con Docker Compose.

## Estructura

```
manage.py
core/                 paquete del proyecto (Arquitecto en Fase 0; después solo Despachante)
  settings/           base.py, dev.py, prod.py, test.py (todo sale de .env / entorno)
  costs/              guard de presupuesto (0.2)
  contracts/          Protocols + dataclasses + fakes.py (0.3)
  notify/             interfaz Notifier
  celery.py, urls.py, wsgi.py, asgi.py
apps/<app>/           apps Django: name="apps.<app>", label="<app>"; tests en apps/<app>/tests/
apps/consultas/       consultas de la web del estudio (Ulisao): endpoint, modelo y plan de trabajo
apps/marketing/       piezas de Instagram (carrusel/historia; los reels son a mano y no cuentan): guion de Sonnet + render Remotion (remotion/), métricas a mano, estrategia 70/30 e ideas semanales (README.md)
apps/estudio/negocio.py  presupuestos (PDF con fpdf2 + Geist en pdf/), cobros y horas (`/horas`, `/cobros`)
apps/estudio/agentes.py  agentes S6: seguimiento (borradores de WhatsApp, nunca se mandan), revisión semanal (domingo) y monitor de webs de clientes (`Contacto.web`)
apps/estudio/tasks.py   publicación del día a Telegram (cada 15 min); el bot suma /publicada, /metricas y /publicadas (apps/bot/handlers/publicaciones.py)
apps/archivos/        adjuntos (png/jpg/mp4/pdf/txt/zip…) de piezas, proyectos y consultas en MEDIA_ROOT/adjuntos, solo vía vistas staff del panel; `importar_adjuntos <zip|carpeta>...`
sitio/                web del estudio (estática, Cloudflare Pages)
tests/e2e/            tests de integración (QA)
docs/                 fases/, CONTRATOS.md, COLA.md, decisiones.md
```

## Carpetas por agente

Cada agente edita **solo** su carpeta. Cambios fuera de ella se piden al Despachante.

| Agente | Carpeta | Tareas |
| --- | --- | --- |
| Despachante | `docs/COLA.md`, `PROGRESS.md`, `PENDIENTES_ULISES.md`, merges | reparte, integra, push |
| Arquitecto | `core/`, `docs/CONTRATOS.md` | 0.x |
| Datos | `apps/leads/` | 1.D* |
| IA | `apps/llm/` | 1.I*, 3.I* |
| Telegram | `apps/bot/` | 1.T*, 2.T*, 3.T*, 4.T* |
| Personal | `apps/personal/` | 4.P* |
| Consultas | `apps/consultas/` | 9.C* |
| Marketing | `apps/marketing/` | 12.M*, 12.R* |
| Sitio | `sitio/` | 9.W* |
| Archivos | `apps/archivos/` | S2 (mejoras panel/bot) |
| Estudio | `apps/estudio/` | 11.E* |
| Panel | `apps/panel/` | 11.P* |
| QA | `tests/e2e/` | N.Q |

## Reglas para subagentes

1. Solo tu carpeta y tu rama (`faseN/<agente>/<id>`, desde `integracion`). Nada de
   `git push --force`, `git reset --hard` en ramas compartidas ni borrar ramas.
2. Nunca preguntes. Si algo es ambiguo, elegí lo más simple compatible con el doc y
   los contratos, y anotalo al final de `docs/decisiones.md` como `- [id] decisión — motivo`.
3. Programá contra `core/contracts/`, nunca contra la implementación de otro agente.
   Lo que no existe, usalo desde `core/contracts/fakes.py`.
4. ¿Hace falta cambiar un contrato? No lo cambies: proponelo al Despachante.
5. Cero claves reales, cero llamadas reales a APIs pagas. Todo HTTP externo mockeado.
6. Cada app numera sus migraciones. No toques migraciones ajenas.
7. Tests de tu tarea y de tu app completa en verde antes de devolver.
8. Un commit por tarea (intermedios ok). Al terminar devolvé estado
   (`hecha` / `hecha_parcial` / `fallida`), mensaje de commit y parte humana.
9. No toques `PROGRESS.md`, `PENDIENTES_ULISES.md` ni `docs/COLA.md`.

## Cómo correr

```bash
docker compose build
docker compose run --rm --no-deps web pytest            # toda la suite
docker compose run --rm --no-deps web pytest apps/leads # una app
docker compose up -d                                    # web, worker, beat, postgres, redis
docker compose run --rm web python manage.py createsuperuser
docker compose down            # (-v borra también los datos)
```

- Los tests usan `core.settings.test` (forzado con `--ds` en `pytest.ini`): SQLite en
  memoria, cache locmem, Celery eager. No necesitan Postgres ni Redis (`--no-deps`).
- El código está montado en `/app`: los cambios se ven sin rebuild. Rebuild solo si
  cambia `requirements.txt` o el `Dockerfile`.
- Sin `.env` funciona todo con defaults. Para claves: `cp .env.example .env` y
  completar. **Nunca commitear `.env`.**
- Postgres y Redis no publican puertos. `web` escucha en `127.0.0.1:${WEB_PORT:-8000}`.
- Settings: compose usa `core.settings.dev` por defecto; en el VPS poner
  `DJANGO_SETTINGS_MODULE=core.settings.prod` y `DJANGO_SECRET_KEY` en `.env`.
- Toda variable de `.env.example` está disponible como `settings.X`.

## Túnel público (Cloudflare, 0.4)

- **URL pública:** `PUBLIC_BASE_URL` en `.env` (placeholder: `https://jarvis.<tu-dominio>`).
  Su host se agrega solo a `ALLOWED_HOSTS` y `CSRF_TRUSTED_ORIGINS`. Webhooks:
  Telegram en `${PUBLIC_BASE_URL}/tg/...`.
- **Healthcheck:** `GET /healthz` → `200 {"status": "ok"}`. Sin auth y sin DB.
- **Servicio:** `cloudflared` (`cloudflare/cloudflared`, versión fijada) está en el
  profile `tunnel`, así `docker compose up` anda sin token. Para levantarlo:
  `docker compose --profile tunnel up -d` (o solo `... up -d cloudflared`).
- **Crear el túnel** (una vez): Cloudflare Zero Trust → Networks → Tunnels → Create
  tunnel → Cloudflared → nombre `jarvis` → copiar el token (lo que sigue a
  `--token` en el comando que muestra) a `CLOUDFLARE_TUNNEL_TOKEN` en `.env`.
  En *Public Hostnames* agregar, con service `HTTP` → `web:8000`:
  `jarvis.<dominio>` path `^/healthz$`, y path `^/tg/.*` (y `^/api/ulisao/.*` para la web).
  **No publicar `/admin`** (ni un hostname sin path). Si se quiere el admin desde
  afuera: hostname aparte con Cloudflare Access (Zero Trust → Access → Applications) y
  ese hostname en `ADMIN_HOSTS` (`ADMIN_VIA_TUNNEL=true` solo ya no alcanza). Por
  defecto Django devuelve 404 a `/admin` y `/panel` cuando el request trae
  `Cf-Ray`/`Cf-Connecting-Ip` y el host no está en `ADMIN_HOSTS` (segunda capa); desde
  la LAN (`127.0.0.1:8000`) el admin anda normal.
- **Probar:** `curl -i https://jarvis.<dominio>/healthz` desde fuera de la red
  (ej. datos del celular) → 200. `curl -i https://jarvis.<dominio>/admin/` → 404.
- **Rotar el token:** en el dashboard, Tunnels → `jarvis` → *Refresh token* (o crear
  un túnel nuevo con las mismas rutas) → poner el token nuevo en `.env` →
  `docker compose --profile tunnel up -d cloudflared` (recrea el contenedor) →
  verificar `/healthz` desde afuera → revocar el viejo (si fue túnel nuevo, borrar el
  túnel viejo; *Refresh token* invalida el anterior sola). Nunca commitear el token.

## Commits

```
[faseN][agente] <id>: <resumen corto>

- Qué: ...
- Tests: ...
- Parte humana: ...
- Decisiones: ...
```
