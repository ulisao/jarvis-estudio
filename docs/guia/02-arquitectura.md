# Arquitectura de Jarvis del Estudio

> **Actualización 2026-11-08:** se eliminaron del proyecto la **voz** (Vapi, widget, `/voice/`, `/llamadas`, "Lo llamo después", voz local Whisper/Piper) y la **Fábrica** (`/armar`, `apps/factory`, `templates_repo/`, builder, Cloudflare Pages de previews). Las secciones marcadas *(eliminado)* quedan como nota histórica; las menciones sueltas a esas piezas en el resto de la guía están obsoletas. Ver `docs/CONTEXTO.md`.

Referencia para entender cómo funciona el sistema y qué hace **cada archivo** del repo.
Está escrita para alguien que sabe programar pero no escribió este código (lo escribieron
agentes). Si algo se rompe, acá tenés el mapa para encontrar dónde mirar.

- Qué es y cómo se ve el sistema entero: [1. Vista general](#1-vista-general)
- Las ideas que hay que entender antes de tocar nada: [2. Conceptos clave](#2-conceptos-clave)
- Qué pasa paso a paso en cada flujo: [3. Flujos de punta a punta](#3-flujos-de-punta-a-punta)
- Qué hace cada archivo: [4. Mapa de archivos](#4-mapa-de-archivos)
- Dónde se guardan los datos: [5. Datos](#5-datos)
- Cómo está el proyecto hoy: [6. Estado actual y decisiones vigentes](#6-estado-actual-y-decisiones-vigentes)

Convención: los nombres entre backticks (`archivo.py`, `función()`, `VARIABLE`) existen
tal cual en el código. Los ids como `1.D4` o `3.F4` son las tareas del plan original
(`docs/fases/`, solo lectura); aparecen en los comentarios del código y en
`docs/decisiones.md`.

---

## 1. Vista general

Jarvis es una herramienta interna de **un solo usuario** (Ulises). Tiene cuatro módulos:

| Módulo | Para qué sirve | Dónde vive |
| --- | --- | --- |
| **Prospector** | Busca comercios de la zona en Google Places, revisa su web, los puntúa con Claude (0–100) y te manda un brief diario con los mejores. El CRM es el Django Admin. | `apps/leads/`, `apps/llm/`, `apps/bot/` |
| **Voz (Vapi)** | Un botón "Hablar con el asistente" en la web del estudio. Atiende al cliente por voz (Vapi), agenda llamadas o te avisa "quiere hablar ahora". | `apps/voice/`, `web_widget/` |
| **Fábrica de servicios** | Con `/armar` genera (con Claude) el contenido de una landing, un bot de WhatsApp (flujo n8n) o un asistente de voz para un lead, lo compila y sube la landing como preview a Cloudflare Pages. | `apps/factory/`, `templates_repo/`, `apps/llm/` |
| **Asistente personal** | Lee Notion y Google Calendar para armar tu agenda, entiende mensajes libres por Telegram ("recordame el jueves...") y escribe recordatorios/ideas en Notion. | `apps/personal/`, `apps/bot/` |

Todo el manejo cotidiano es por **Telegram** (un bot que solo te responde a vos) y por el
**Django Admin** (`/admin/`). Todo gasto de API pasa por un guard de presupuesto
(`core/costs`, tope USD 10/mes).

### Diagrama de contenedores y servicios externos

```mermaid
flowchart LR
    subgraph Externos["Servicios externos"]
        TG[Telegram Bot API]
        ANT[Anthropic API<br/>Haiku / Sonnet]
        PL[Google Places API New]
        VAPI[Vapi<br/>voz en la nube]
        NOT[Notion API]
        GCAL[Google Calendar API]
        CFP[Cloudflare Pages<br/>previews]
        CFT[Cloudflare Tunnel]
    end

    subgraph Compose["docker compose (VPS)"]
        CLOUD[cloudflared<br/>profile tunnel]
        WEB[web<br/>gunicorn :8000]
        WORKER[worker<br/>Celery]
        BEAT[beat<br/>Celery beat]
        PG[(postgres 16<br/>volumen pgdata)]
        RD[(redis 7<br/>volumen redisdata)]
        BUILDER[builder<br/>Node 22 :8787]
        STT[stt<br/>faster-whisper<br/>profile voice]
        TTS[tts<br/>Piper<br/>profile voice]
    end

    NAV[Navegador con el widget<br/>web del estudio] -->|GET /voice/status| CFT
    TG -->|webhook /tg/SECRET| CFT
    VAPI -->|POST /voice/webhook| CFT
    CFT --> CLOUD --> WEB

    WEB --> PG
    WEB --> RD
    WORKER --> PG
    WORKER --> RD
    BEAT -->|encola tareas| RD
    RD -->|entrega tareas| WORKER

    WEB -->|mensajes al owner, clasificación| TG
    WEB --> ANT
    WORKER --> TG
    WORKER --> ANT
    WORKER --> PL
    WORKER --> NOT
    WEB --> NOT
    WORKER --> GCAL
    WEB --> GCAL
    WORKER -->|POST /build| BUILDER
    WORKER --> CFP
    WEB -.->|solo si se activa la voz local| STT
    WEB -.-> TTS
    NAV -->|carga el SDK y llama| VAPI
```

Qué hace cada contenedor (nombres de servicio de `docker-compose.yml`):

| Servicio | Imagen | Qué hace | Arranca por defecto |
| --- | --- | --- | --- |
| `web` | build del `Dockerfile` (Python 3.12) | Al arrancar corre `migrate --noinput` y luego `gunicorn core.wsgi:application` con 2 workers en `:8000`. Sirve el Admin, `/healthz`, el webhook de Telegram (`/tg/...`), el webhook de Vapi y el estado/archivos del widget (`/voice/...`). Publica solo en `127.0.0.1:${WEB_PORT:-8000}`. | Sí |
| `worker` | la misma imagen | `celery -A core worker --concurrency=2`. Ejecuta las tareas: prospección, puntuación, brief, `/armar`, avisos de llamadas, purgas. | Sí |
| `beat` | la misma imagen | `celery -A core beat`. Solo mira el reloj y encola las tareas programadas (sección 2.3). No ejecuta nada. | Sí |
| `postgres` | `postgres:16` | Base de datos (volumen `pgdata`). Healthcheck `pg_isready`. Sin puertos publicados. | Sí |
| `redis` | `redis:7` | Broker y backend de Celery, y también la **caché de Django** (locks, notas pendientes, cachés de Notion/Calendar). Volumen `redisdata`. | Sí |
| `builder` | `node:22-slim` | Servidor Node mínimo (`apps/factory/node_builder/server.mjs`, `:8787`) que compila las plantillas a pedido del `worker`. La imagen Python no tiene Node. | Sí (no tiene profile) |
| `cloudflared` | `cloudflare/cloudflared:2026.10.3` | Túnel de Cloudflare hacia `web:8000`. Necesita `CLOUDFLARE_TUNNEL_TOKEN`. | **No**: profile `tunnel` |
| `stt` | build de `apps/personal/voice_local/stt/` | Whisper local (transcribe audio). | **No**: profile `voice` |
| `tts` | build de `apps/personal/voice_local/tts/` | Piper local (texto a voz). | **No**: profile `voice` |

`web`, `worker` y `beat` montan el repo en `/app` (`.:/app`): un cambio de código se ve
sin rebuild (hay que reiniciar el servicio para que Python lo recargue). Solo hay que
reconstruir la imagen si cambia `requirements.txt` o el `Dockerfile`.

---

## 2. Conceptos clave

### 2.1 Puertos, contratos, registro y fakes (`core/contracts`, `JARVIS_PORTS`)

Esta es la idea de diseño más importante. Los agentes trabajaban en paralelo y no podían
depender del código de otro. Entonces se definió:

- **Contratos** (`core/contracts/types.py`, `ports.py`): dataclasses (`Lead`, `Call`,
  `Item`, `Deliverable`...) y `typing.Protocol` de cada "puerto" (`LeadRepository`,
  `LLMClient`, `Notifier`, `CalendarPort`, `PersonalContext`, `PersonalWriter`,
  `CallLog`, `ServiceBuilder`). Python puro, sin Django.
- **Registro** (`core/contracts/registry.py`): `get_lead_repository()`,
  `get_llm_client()`, `get_notifier()`, etc. Cada app pide lo que necesita al registro y
  **nunca importa la implementación de otra app**.
- **`JARVIS_PORTS`** (en `core/settings/base.py`): diccionario `{puerto: "ruta.dotted.Clase"}`
  que decide qué implementación real se usa:

  | Puerto | Implementación real |
  | --- | --- |
  | `notifier` | `apps.bot.notifier.TelegramNotifier` |
  | `lead_repository` | `apps.leads.repository.DjangoLeadRepository` |
  | `llm_client` | `apps.llm.client.AnthropicLLMClient` |
  | `call_log` | `apps.voice.call_log.DjangoCallLog` |
  | `personal_context` | `apps.personal.context.NotionPersonalContext` |
  | `personal_writer` | `apps.personal.context.NotionPersonalContext` (la misma clase implementa los dos) |
  | `service_builder` | `apps.factory.builder.TemplateServiceBuilder` |
  | `calendar` | `apps.personal.calendar.GoogleCalendar` |

- **Fakes** (`core/contracts/fakes.py`): una implementación en memoria de cada puerto.
  Si un puerto no está en `JARVIS_PORTS` (o está vacío), el registro usa el fake. En
  `core/settings/test.py` `JARVIS_PORTS` es `{}`: **los tests unitarios usan todos los
  fakes**; los e2e (`tests/e2e/`) enchufan las implementaciones reales con HTTP mockeado.
- **Conformidad** (`core/contracts/conformance.py`): chequeos reutilizables que corren
  igual contra el fake y contra la implementación real, para que no se desvíen.

Consecuencias prácticas:

- Para "cambiar quién hace X" se cambia una línea de `JARVIS_PORTS`, no el código que lo usa.
- Las instancias se **cachean por proceso** (`registry._instances`). Si cambiás
  `JARVIS_PORTS` hay que reiniciar los contenedores.
- Si algo "anda con datos de mentira", lo primero es revisar si el puerto está en
  `JARVIS_PORTS` (`registry.is_fake("notifier")` te lo dice).
- El contrato completo está en `docs/CONTRATOS.md`. Solo el Despachante (o vos) cambia
  contratos y `JARVIS_PORTS`.

### 2.2 Guard de presupuesto (`core/costs`)

Todo gasto de API pasa por dos llamadas: `costs.allow(clave, estimado_usd)` **antes** y
`costs.track(clave, concepto, usd_real, **metadata)` **después**. `track` escribe una fila
en el modelo `ApiCost` (visible, solo lectura, en Admin → "Gastos de API").

| Clave | Techo mensual |
| --- | --- |
| `anthropic:haiku` | `MONTHLY_BUDGET_USD` (10) |
| `anthropic:sonnet`, `anthropic`, `google_places`, `vapi` | `BUDGET_HARD_STOP_USD` (9) |

`allow` devuelve `True` si `gasto_del_mes + estimado < techo`. Con USD 9 gastados se apagan
voz, Sonnet y Places; queda solo Haiku hasta USD 10. El "mes" es el mes calendario en
`America/Argentina/Cordoba`. Cuando `AnthropicLLMClient` no puede usar Sonnet, cae a Haiku
(loguea el aviso y marca `economico=True` en el contenido); si tampoco hay Haiku, lanza
`BudgetExceeded`. Places además lleva su propio contador de requests (filas `ApiCost` de
`google_places` con `usd=0` y `metadata.requests=1`), con tope `PLACES_MONTHLY_REQUEST_LIMIT`
(900). No es atómico entre procesos (un usuario, el margen 9→10 lo absorbe).

`/gasto` en Telegram y la última línea del brief muestran este gasto. Precios de Claude:
único lugar `apps/llm/pricing.py` (`PRICES`, `MODEL_IDS`).

### 2.3 Celery: tareas y beat

Celery se configura en `core/celery.py` (app `jarvis`, lee `CELERY_*` de settings y
autodescubre `tasks.py` de cada app). El broker y el backend son Redis (`REDIS_URL`). El
horario del **beat** está en `CELERY_BEAT_SCHEDULE` de `core/settings/base.py`, en hora de
Córdoba (`CELERY_TIMEZONE`):

| Nombre en beat | Tarea | Cuándo | Qué hace |
| --- | --- | --- | --- |
| `daily_brief` | `apps.bot.tasks.daily_brief` | lunes a viernes 07:30 | Arma y manda el brief unificado por Telegram |
| `prospect_weekly` | `apps.leads.tasks.prospect_weekly` | domingos 02:00 | Búsqueda en Places, refresco y chequeo de webs; manda un resumen |
| `score_pending` | `apps.llm.tasks.score_pending` | domingos 04:00 | Manda a Claude (Batch API) los leads `nuevo` |
| `collect_scores` | `apps.llm.tasks.collect_scores` | cada 30 min | Cobra los batches abiertos y guarda los scores |
| `purge_transcripts` | `apps.voice.tasks.purge_transcripts` | todos los días 03:30 | Borra transcripciones/grabaciones de llamadas de más de 30 días |
| `purge_old_previews` | `apps.factory.tasks.purge_old_previews` | todos los días 03:45 | Borra de Cloudflare Pages los previews de más de 60 días |

Tareas que **no** están en el beat (se disparan desde otro lado):

| Tarea | La dispara | Para qué |
| --- | --- | --- |
| `apps.bot.tasks.build_and_report` | botón "Sí, armar" de `/armar` | Arma el borrador y avisa el resultado |
| `apps.bot.tasks.notify_call_summary` | `apps/voice/report.py` (por nombre, con `send_task`) | Manda el resumen de una llamada terminada |
| `apps.bot.tasks.remind_callback` | botón "Lo llamo después" (con `countdown=7200`) | Recordatorio a las 2 horas |
| `apps.voice.tasks.mark_callback_pending` | botón "Lo llamo después" (por nombre) | Marca `callback_pendiente` en el `Call` |
| `apps.factory.tasks.build_deliverable` | disponible para uso programático | Arma un borrador con el `service_builder` |
| `apps.leads.tasks.prospect_weekly` | también `/buscar ahora` (por nombre) | Prospección manual |

Detalles útiles:

- Las apps se llaman **por nombre** (`current_app.send_task("apps.leads.tasks...")`) cuando
  no deben importarse entre sí.
- `prospect_weekly` toma un lock en la caché (`prospect_weekly_lock`, 3 horas) para no
  correr dos veces a la vez; si un worker muere a mitad, el lock expira solo.
- `beat` guarda su estado en `/tmp/celerybeat-schedule` dentro del contenedor (se pierde
  al recrearlo; no importa, los horarios son cron).
- En tests `CELERY_TASK_ALWAYS_EAGER=True`: las tareas corren en el mismo proceso.

### 2.4 Webhook de Telegram y router con autodescubrimiento

Telegram no se consulta (no hay polling): Telegram hace `POST` a
`PUBLIC_BASE_URL/tg/<TELEGRAM_WEBHOOK_SECRET>` (lo registra el comando
`set_telegram_webhook`). Camino de un mensaje:

1. `core/urls.py` manda `tg/` a `apps/bot/urls.py`, que manda `<secret>` a
   `apps/bot/views.py::webhook`.
2. `webhook` verifica **dos veces** el secreto (el del path y el header
   `X-Telegram-Bot-Api-Secret-Token`, con `hmac.compare_digest`). Path mal → 404; header
   mal → 403; JSON inválido → 200 sin hacer nada (para que Telegram no reintente).
3. `router.dispatch(update)` (`apps/bot/router.py`) parsea el update y **descarta sin
   responder** todo lo que no venga del chat `TELEGRAM_OWNER_CHAT_ID`.
4. Según el tipo: `/comando` → handler registrado con `@router.command`; botón inline →
   handler cuyo prefijo de `callback_data` matchee (gana el más largo, `@router.callback`);
   texto libre o audio → `@router.message("text" | "voice" | "audio")`.
5. Cualquier excepción de un handler se loguea y se responde 200 igual: un handler roto no
   hace que Telegram reintente en loop.

**Autodescubrimiento:** `apps/bot/apps.py::BotConfig.ready()` llama a
`handlers.autodiscover()`, que importa todos los módulos de `apps/bot/handlers/` (que no
empiecen con `_`). Cada módulo se registra solo con los decoradores. **Para agregar un
comando: crear un archivo en `handlers/` y usar `@router.command(...)`; no hay que tocar
nada más.** Registrar el mismo comando dos veces lanza `ValueError` al arrancar.

Los mensajes salen por `OwnerBot` (`apps/bot/telegram_api.py`), que **no acepta chat_id**:
siempre le habla al owner, así que es imposible mandarle algo a otro chat. Usa Markdown
legacy y, si Telegram rechaza el formato ("can't parse entities"), reintenta en texto
plano.

Comandos y prefijos de botón definidos hoy (detalle en la sección 4.2):

| Comando | Qué hace |
| --- | --- |
| `/start`, `/help` | Saludo y lista de comandos (`/help` lee el router) |
| `/pendientes` | Leads en estado `contactar` |
| `/lead <texto>` | Busca un lead y muestra su ficha con botones |
| `/nota <id> <texto>` | Agrega una nota al historial de un lead |
| `/gasto` | Gasto del mes por proveedor y estado del tope |
| `/buscar ahora` | Corre la prospección semanal ya (pide confirmación) |
| `/llamadas` | Últimas 10 llamadas de voz y gasto de voz |
| `/armar landing\|bot\|recepcionista <lead>` | Arma un borrador de la Fábrica (pide confirmación de costo) |

| Prefijo de `callback_data` | Módulo | Botón |
| --- | --- | --- |
| `lead:<id>:contactar\|descartar\|mastarde\|ok` | `handlers/leads.py` | Botones del brief |
| `ficha:<id>[:<acción>]` | `handlers/commands_leads.py` | Ficha de `/lead` |
| `armar:pick\|ask\|ok:<kind>:<id>`, `armar:no` | `handlers/commands_build.py` | `/armar` |
| `prospect:confirm`, `prospect:cancel` | `handlers/commands_prospect.py` | `/buscar ahora` |
| `llamar_despues:<dígitos>` | `handlers/voice.py` | "Lo llamo después" |
| `nl:nota:<token>:<id>`, `nl:cancel:<token>` | `handlers/natural.py` | Nota de lenguaje natural con varios leads posibles |

### 2.5 Capas de settings (`core/settings`)

| Módulo | Cuándo se usa | Qué cambia |
| --- | --- | --- |
| `base.py` | Siempre (los otros lo importan con `*`) | Todo lo común; lee el entorno y el `.env` (opcional). Variables vacías (`FOO=`) valen como ausentes y toman el default. |
| `dev.py` | Default de compose (`DJANGO_SETTINGS_MODULE=core.settings.dev`) | `DEBUG=True`, `SECRET_KEY` de desarrollo, `ALLOWED_HOSTS="*"`. No arranca con `CLOUDFLARE_TUNNEL_TOKEN` o `PUBLIC_BASE_URL` https (salvo `ALLOW_DEV_WITH_TUNNEL=true`) |
| `prod.py` | VPS (`core.settings.prod` en `.env`) | Exige `DJANGO_SECRET_KEY` (y `GOOGLE_TOKEN_KEY` si hay `GOOGLE_OAUTH_CLIENT_ID`; si falta, `ImproperlyConfigured`), cookies `Secure` y sesión de 12 h, HSTS de un año (sin subdominios ni preload), `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: same-origin`; confía en `X-Forwarded-Proto` (TLS termina en Cloudflare) |
| `test.py` | pytest (forzado con `--ds` en `pytest.ini`) | SQLite en memoria, caché locmem, Celery eager, **todas las claves externas vacías**, `JARVIS_PORTS={}` (fakes) |

Notas:

- `manage.py` usa `dev` por defecto; `core/wsgi.py` y `core/asgi.py` usan `prod` por
  defecto; `core/celery.py` usa `dev`. En compose, la variable de entorno manda sobre
  todos esos defaults.
- El host de `PUBLIC_BASE_URL` se agrega solo a `ALLOWED_HOSTS` y `CSRF_TRUSTED_ORIGINS`.
- `LOG_LEVEL` (default `INFO`) existe en `base.py` aunque no figura en `.env.example`.
- `DATABASE_URL` sin definir apunta a `postgres://jarvis:jarvis@postgres:5432/jarvis`.
- Algunas variables no están en `base.py` y se leen con `getattr(settings, ...)` y, si no
  están, de `os.environ` (por ejemplo `STT_URL`/`TTS_URL`, y varias de Google): como
  compose pasa el `.env` completo al entorno de los contenedores, funcionan igual.

### 2.6 Perfiles de compose (`tunnel`, `voice`)

- **`tunnel`**: `docker compose --profile tunnel up -d` levanta además `cloudflared`. Sin
  ese profile `docker compose up -d` anda sin token. Sin túnel, Telegram y Vapi no pueden
  llegar a tu servidor (necesitan una URL https pública).
- **`voice`**: `docker compose --profile voice up -d` levanta `stt` y `tts` (voz local con
  Whisper y Piper). **Hoy está apagado a propósito** (sección 6). Están definidos en
  `apps/personal/voice_local/compose.voice.yml`, que el compose raíz incluye con
  `include:` (igual que `apps/factory/compose.builder.yml`).
- Un servicio con profile solo se levanta si lo nombrás explícitamente
  (`docker compose up -d stt`) o activás el profile.

### 2.7 Seguridad en una mirada

- `/admin` **no se publica** en el túnel. Segunda capa: `BlockAdminViaTunnelMiddleware`
  (`core/middleware.py`) devuelve 404 a `/admin*` y `/panel*` si el request trae `Cf-Ray` o
  `Cf-Connecting-Ip` y el host no está en `ADMIN_HOSTS` (el hostname con Cloudflare Access).
  Desde la LAN (`127.0.0.1:8000`) anda normal. El login del admin se frena 15 min tras 10
  fallos desde la misma IP.
- Los únicos endpoints públicos son `/healthz`, `/tg/webhook/` (header
  `X-Telegram-Bot-Api-Secret-Token`), `/tg/llamar/<número>`, `/api/ulisao/consultas/`,
  `/voice/webhook` (header `X-Vapi-Secret`), `/voice/status` y `/voice/widget/<archivo>`.
  No hay API REST (DRF se sacó: no tenía ninguna vista).
- Nada se manda a comercios ni a leads. Todo aviso va solo a tu chat. Las plantillas que se
  entregan a un cliente corren en la cuenta del cliente, no en Jarvis.
- Notion: solo se **lee** y se **crea** (lista blanca `GET /v1/databases/{id}` y
  `POST /v1/pages`); nunca se edita ni se borra.

---

## 3. Flujos de punta a punta

### 3.1 Prospección semanal → puntuación → brief diario

**Domingo 02:00 — prospectar** (`apps/leads/tasks.py`)

1. `beat` encola `apps.leads.tasks.prospect_weekly`; el `worker` la toma.
2. Toma el lock de caché `prospect_weekly_lock` (si ya está, devuelve `{"skipped": "lock"}`).
3. `run_prospection()`:
   1. **Búsquedas.** Por cada `SearchTarget` con `activo=True` (semilla: 6 localidades × 8
      rubros = 48) llama `places.run_search(target)`. Eso usa `PlacesClient.search`, que
      antes de cada request verifica `GOOGLE_PLACES_KEY`, el cupo `PLACES_MONTHLY_REQUEST_LIMIT`
      y `costs.allow("google_places", 0)`; hace `POST places:searchText` con el texto
      `"<rubro> en <localidad>"` y registra la request con `costs.track("google_places", ..., 0, requests=1)`.
      Cada resultado se guarda con `DjangoLeadRepository.upsert_from_place` (idempotente por
      `place_id`; un lead nuevo queda `nuevo`; uno existente **no** pierde estado ni score).
   2. **Refresco.** Leads con `refreshed_at` de más de 30 días se actualizan con Place Details
      (`places.refresh_place`), mientras queden más de 50 requests del mes. Si Google
      responde 404 (el lugar ya no existe) `_forget_place` borra los datos de Google y, si
      el lead no había avanzado de `contactar`, lo pasa a `descartado` con una `Interaction`.
   3. **Chequeo de web.** Para los leads tocados sin `web_check` (o con más de 30 días, o con
      la web cambiada) `webcheck.check_leads` hace un GET a la home (timeout 8 s, 1 reintento)
      y guarda en `Lead.web_check`: https, viewport, link a WhatsApp, año del footer, si la
      "web" es un perfil de red social, etc.
4. Manda un resumen a Telegram (`format_summary` vía `get_notifier().send`). Si falta
   `GOOGLE_PLACES_KEY` el resumen dice que no corrió; si se cortó por cupo, lo avisa.

**Domingo 04:00 — puntuar** (`apps/llm/tasks.py`, `apps/llm/client.py`, `apps/llm/scoring.py`)

5. `score_pending`: lista los leads `nuevo` que no estén ya en un batch abierto y llama
   `AnthropicLLMClient.score_leads_batch(leads)`: un request de la **Batch API** por lead con
   Haiku, system = `apps/llm/prompts/score_lead.md` (v2) y como mensaje el JSON del lead
   (sin teléfono, dirección ni `place_id`). Estima el costo (`apps/llm/tokens.py`) y consulta
   `costs.allow("anthropic:haiku", ...)` antes. Guarda un `ScoreBatch` `abierto`.
6. **Cada 30 minutos** `collect_scores` mira los batches abiertos. `collect_batch` lanza
   `BatchNotReady` hasta que el batch termina. Cuando termina valida cada respuesta con
   pydantic (descarta las inválidas), guarda `save_score` y, **solo si el lead seguía
   `nuevo`**, lo pasa a `sugerido`. El costo (precio de Batch, 50%) se registra una vez por
   batch. Un batch abierto de más de 29 horas pasa a `fallido` y sus leads vuelven a estar
   disponibles el domingo siguiente.

**Lunes a viernes 07:30 — brief** (ver 3.5)

7. El brief incluye el top 3 de leads (`pending_for_brief`: `sugerido` + `mas_tarde`
   vencidos, por score). Cada lead trae botones **Contactar / Descartar / Más tarde**
   (`lead:<id>:<acción>`, handler `handlers/leads.py::lead_button`). Solo cambian el estado en
   el CRM (`apply_action`; "Más tarde" pone `next_action_at` a 7 días) y dejan una
   `Interaction`. **Nunca se manda nada al comercio**; contactar es a mano.

### 3.2 Llamada de un cliente por la web → webhook → `Call` → alerta en Telegram *(eliminado)*

*Eliminado el 2026-11-08: esta parte del sistema ya no existe (ver `docs/CONTEXTO.md`).*

### 3.3 `/armar` → generación de contenido → build → preview en Cloudflare Pages *(eliminado)*

*Eliminado el 2026-11-08: esta parte del sistema ya no existe (ver `docs/CONTEXTO.md`).*

### 3.4 Mensaje libre por Telegram → intención → Notion / CRM

1. Escribís algo sin `/` (`recordame el TP del jueves`). `router.dispatch` lo manda al handler
   `@router.message("text")` → `handlers/natural.py::natural_text`. Un audio o nota de voz
   recibe "La voz está desactivada por ahora" (`voice_disabled`); no se transcribe nada.
2. `natural.classify(text, now)` (`apps/bot/natural.py`) llama a Haiku
   (`llm_client.complete`, una llamada, `max_tokens=200`) con `CLASSIFY_SYSTEM` y devuelve un
   `Intent` con `intencion` ∈ `recordatorio | idea | nota_lead | pregunta | otro`, `titulo`,
   `fecha`, `lead`, `texto`. JSON inválido → "no entendí" (sin reintentar); `BudgetExceeded` →
   aviso de sin presupuesto; otro error → "no pude interpretar".
3. Según la intención:
   - **`recordatorio`** → `personal_writer.add_item("Compromisos y agenda", titulo, fecha)`;
     **`idea`** → `add_item("Ideas", ...)`. `NotionWriter` crea una página en la `NotionSource`
     escribible correspondiente, descubriendo el schema con `GET /v1/databases/{id}` y creando
     con `POST /v1/pages`. Confirma en el chat ("⏰ Anotado en ..."). Si Notion falla, muestra el
     error (no reintenta).
   - **`nota_lead`** → `repo.search(lead)`: con **un** resultado crea una `Interaction` `nota`
     (origen `telegram`); con varios, botones `nl:nota:<token>:<lead_id>` (la nota espera 1 hora
     en caché bajo `<token>` y se consume al primer toque).
   - **`pregunta`** → `natural.answer_question`: arma un contexto de texto plano con
     `today_items`, `week_deadlines`, leads y llamadas pendientes y le pide a Haiku que responda
     (`max_tokens=400`); cada fuente falla por separado.
   - **`otro`** → mensaje de ayuda.
4. Esto corre **dentro del request del webhook** (proceso `web`), no en Celery.

### 3.5 Brief unificado (lunes a viernes 07:30)

1. `beat` encola `apps.bot.tasks.daily_brief` (`apps/bot/tasks.py`).
2. `unified.build_unified_brief(now)` → `gather(now)` lee **cada puerto por separado** (si uno
   falla, esa sección dice "No pude leer ..." y el resto sale igual):
   - `personal_context.today_items()`: páginas de Notion con fecha de hoy + eventos de Google
     Calendar de hoy (base "Calendario").
   - `personal_context.week_deadlines()`: vencimientos de mañana a hoy+7 (solo Notion).
   - `lead_repository.pending_for_brief(3)`: top 3 leads.
   - `call_log.pending_callbacks()`: llamadas para devolver.
3. `summarize(data)`: **solo** el resumen de 3 líneas del principio lo redacta Haiku
   (`llm_client.complete`, pasa por `core.costs`). Si no hay datos no llama al LLM; si falla o no
   hay presupuesto, sale una plantilla con conteos (`fallback_summary`).
4. `render_unified_brief` arma el texto (encabezado, `📝` resumen, 📅 Hoy, 🗓 Esta semana,
   🎯 Top leads, 📌 Para devolver, 💰 gasto del mes) y los botones de leads. Si supera 4096
   caracteres (límite de Telegram) recorta las listas a la mitad, hasta 3 veces.
5. `get_notifier().send(text, buttons)` (silencioso). Si armarlo explota, manda igual un mensaje
   corto "No pude armar el brief hoy".
6. Al tocar un botón de lead, el handler re-renderiza el brief: el resumen se recupera del texto
   del mensaje (bloque `📝`) para no gastar otra llamada al LLM.

---

## 4. Mapa de archivos

La columna "cuándo lo tocarías" es orientativa. Las carpetas `tests/` se describen en una
línea al final de cada sección; **no** se documenta test por test.

### 4.1 Raíz del repo

| Archivo | Qué hace | Cuándo lo tocarías |
| --- | --- | --- |
| `CLAUDE.md` | Instrucciones para los agentes de IA (stack, estructura, reglas, cómo correr, túnel) | Si cambia el flujo de trabajo con agentes |
| `PROGRESS.md` | Bitácora por tarea (3–5 líneas cada una), la mantiene el Despachante | Para saber qué se hizo y qué quedó a medias |
| `PENDIENTES_ULISES.md` | Lo que solo vos podés hacer (claves, OAuth, pruebas reales) con pasos y cómo verificar | Es tu checklist de puesta en marcha |
| `docker-compose.yml` | Define `web`, `worker`, `beat`, `postgres`, `redis`, `cloudflared` e incluye `stt`/`tts` y `builder` | Cambiar puertos, comandos, volúmenes, versiones de imagen |
| `Dockerfile` | Imagen Python 3.12-slim: instala `requirements-dev.txt` (o solo `requirements.txt` con `INSTALL_DEV=false`), copia el repo y corre como `jarvis` (uid 1000), `gunicorn` por defecto. Sin Node | Cambiar versión de Python o dependencias del sistema |
| `.env.example` | Plantilla de todas las variables de entorno (copiar a `.env`, que nunca se commitea) | Al agregar una variable nueva |
| `requirements.txt` / `requirements-dev.txt` | Dependencias Python fijadas (Django 5.2.18, Celery, anthropic 0.64.0, httpx, notion-client, cryptography 50) y, aparte, las de tests (pytest, respx, freezegun...) | Al actualizar o agregar librerías (después: `docker compose build`) |
| `manage.py` | Entrada de comandos de Django (`DJANGO_SETTINGS_MODULE` por defecto `core.settings.dev`) | Casi nunca |
| `pytest.ini` | pytest con `--ds=core.settings.test`, busca en `core apps tests` archivos `test_*.py` | Si cambia la estructura de tests |
| `.gitignore` | Ignora `.env`, `builds/`, `node_modules/`, modelos de voz, `.claude/worktrees/`, etc. | Si aparece un archivo generado que no debe commitearse |
| `.gitattributes` | `docs/decisiones.md merge=union` (varios agentes agregan al final sin conflicto) | Casi nunca |
| `.dockerignore` | Qué no entra a la imagen (`.git`, `.env`, `builds`, `node_modules`...) | Casi nunca |
| `odd/tasks/guia-usuario.md` | Documento de seguimiento de la tarea "guía de usuario" (esta guía) | Solo mientras se escribe la guía |
| `.claude/`, `.atl/` | Configuración local de las herramientas de IA (no forman parte de Jarvis; `.claude/worktrees/` está ignorado) | No |
| `docs/COLA.md` | Cola de tareas del plan con su estado (`hecha`, `hecha_parcial`...) | Para ver qué quedó parcial |
| `docs/CONTRATOS.md` | Contrato de cada puerto, tipos, presupuesto y registro | Antes de cambiar un puerto o tipo |
| `docs/decisiones.md` | Decisiones que los agentes tomaron sin preguntarte, formato `- [id] decisión — motivo` | Para entender **por qué** algo es como es |
| `docs/fases/` | Especificación original por fase (solo lectura) | Solo para entender la intención |
| `docs/guia/` | Esta guía | — |

### 4.2 `core/` — el núcleo

| Archivo | Qué hace | Cuándo lo tocarías |
| --- | --- | --- |
| `core/__init__.py` | Expone `celery_app` para que Django cargue Celery | Nunca |
| `core/celery.py` | Crea la app Celery `jarvis`, lee `CELERY_*` de settings y autodescubre tareas | Nunca |
| `core/wsgi.py`, `core/asgi.py` | Entradas WSGI (la usa `gunicorn core.wsgi:application`) y ASGI (no se usa) | Nunca |
| `core/urls.py` | Rutas raíz: `healthz`, `admin/`, `tg/` (bot), `voice/` (voz) | Al agregar un endpoint público nuevo |
| `core/views.py` | `healthz`: `GET /healthz` → `200 {"status": "ok"}` sin DB ni auth | Nunca |
| `core/middleware.py` | `BlockAdminViaTunnelMiddleware`: 404 a `/admin*` y `/panel*` si viene por Cloudflare y el host no está en `ADMIN_HOSTS`; `AdminLoginThrottleMiddleware`: 429 al login tras 10 fallos | Si querés el admin desde afuera |
| `core/settings/base.py` | Toda la configuración común: apps instaladas, DB, Redis, Celery, **`CELERY_BEAT_SCHEDULE`**, claves externas, presupuesto, **`JARVIS_PORTS`**, logging | Cambiar horarios, activar/desactivar un puerto, nueva variable |
| `core/settings/dev.py`, `prod.py`, `test.py` | Capas de settings (sección 2.5) | Producción exige `DJANGO_SECRET_KEY` |
| `core/settings/__init__.py` | Vacío | — |
| `core/contracts/__init__.py` | Reexporta tipos, puertos y excepciones (`from core.contracts import Lead`) | Al agregar un tipo/puerto |
| `core/contracts/types.py` | Dataclasses y enums (`LeadStatus`, `ServiceKind`, `Lead`, `Call`, `Item`, `Deliverable`, `Button`...) y helpers `normalize_phone`, `ensure_aware` | Solo vía cambio de contrato |
| `core/contracts/ports.py` | Los `Protocol` de cada puerto y las excepciones `ContractError`, `LeadNotFound`, `BudgetExceeded`, `BatchNotReady` | Solo vía cambio de contrato |
| `core/contracts/registry.py` | `get_<puerto>()`, lee `JARVIS_PORTS`, cachea por proceso, cae al fake; `override()`/`reset()` para tests | Casi nunca |
| `core/contracts/fakes.py` | Un fake en memoria por puerto | Si cambiás un contrato |
| `core/contracts/conformance.py` | Chequeos comunes que valida el fake y la implementación real | Si cambiás un contrato |
| `core/costs/__init__.py` | El guard: `allow`, `track`, `month_total`, `month_by_provider`, `limit_for`, `to_usd` | Para cambiar reglas de presupuesto |
| `core/costs/models.py` | Modelo `ApiCost` (fecha, proveedor, concepto, usd, metadata) | Casi nunca |
| `core/costs/admin.py` | Admin de `ApiCost`, solo lectura | Nunca |
| `core/costs/apps.py` | Config de la app (`label="costs"`) | Nunca |
| `core/costs/migrations/0001_initial.py` | Crea la tabla de gastos | Nunca |
| `core/notify/__init__.py` | Reexporta `Notifier`, `Button`, `get_notifier` (lo que usa cualquier app para mandar mensajes) | Nunca |
| `core/tests/`, `core/costs/tests/` | Tests de contratos/fakes, smoke del proyecto, túnel/healthz/middleware y del guard de costos | — |

### 4.3 `apps/bot/` — Telegram (el Despachante de todo)

No tiene modelos ni migraciones (`models.py` y `admin.py` están vacíos).

| Archivo | Qué hace | Cuándo lo tocarías |
| --- | --- | --- |
| `apps.py` | En `ready()` llama `handlers.autodiscover()` | Nunca |
| `urls.py` | `tg/llamar/<numero>` y `tg/<secret>` | Nunca |
| `views.py` | `webhook` (doble verificación de secreto, dispatch al router) y `call_redirect` (página que abre `tel:`, porque Telegram no admite `tel:` en botones) | Si Telegram no responde (revisar secretos) |
| `router.py` | `Router` con `command`/`callback`/`message`, `Context` (`reply`, `edit`, `answer`), `parse_update`, descarte de chats ajenos | Al cambiar cómo se despachan updates |
| `telegram_api.py` | `OwnerBot`: HTTP a la Bot API (`sendMessage`, `editMessageText`, `answerCallbackQuery`, `setWebhook`), botones a JSON, fallback a texto plano | Errores de envío a Telegram |
| `notifier.py` | `TelegramNotifier` (puerto `notifier`): `send` silencioso, `send_urgent` con sonido y botones Llamar/WhatsApp/"Lo llamo después" | Cambiar formato de avisos |
| `tasks.py` | Tareas Celery: `daily_brief`, `remind_callback`, `notify_call_summary`, `build_and_report` | Cambiar qué se manda y cuándo |
| `brief.py` | Piezas del brief: `budget_line`, `header`, `lead_block`, `lead_buttons`, `escape_md`, `format_usd`, `SERVICE_LABELS` | Cambiar cómo se ve cada lead |
| `unified.py` | Brief unificado 07:30: `gather`, `summarize` (Haiku + plantilla de respaldo), `render_unified_brief` | Agregar/quitar secciones del brief |
| `natural.py` | Lógica de lenguaje natural: prompt `CLASSIFY_SYSTEM`, `parse_intent`, fechas, `question_context`, `answer_question` | Enseñarle una intención nueva a Haiku |
| `build_text.py` | Textos y botones de `/armar` (confirmación de costo, "armando", resultado, errores) | Cambiar mensajes de `/armar` |
| `calls_text.py` | Formato de llamadas (`format_call_line`, `format_pending_callbacks`, minutos del mes) | Cambiar `/llamadas` |
| `voice_alerts.py` | Texto del aviso urgente, recordatorio y resumen de llamada; `call_to_dict`/`call_from_dict` | Cambiar avisos de voz |
| `text.py` | `clip`, `join_blocks` (respetar el límite de 4096), `local_dt` | Nunca |
| `testing.py` | Ayudas de tests: `FakeOwnerBot`, `command_update`, `callback_update` | Solo para tests |
| `management/commands/set_telegram_webhook.py` | Registra el webhook `PUBLIC_BASE_URL/tg/<secreto>` en Telegram (`--drop-pending`) | Al cambiar el dominio o el secreto |
| `handlers/__init__.py` | `autodiscover()` | Nunca |
| `handlers/basic.py` | `/start`, `/help` | Nunca |
| `handlers/commands_leads.py` | `/pendientes`, `/lead`, `/nota` y botones `ficha:` (ficha del lead con historial) | Cambiar la ficha o esos comandos |
| `handlers/leads.py` | Botones del brief `lead:<id>:<acción>`; `apply_action` cambia el estado y deja `Interaction` | Cambiar qué hace cada botón |
| `handlers/commands_costs.py` | `/gasto` (por proveedor, Haiku/Sonnet, requests de Places) | Cambiar el reporte de gasto |
| `handlers/commands_prospect.py` | `/buscar ahora` con confirmación; encola `prospect_weekly` por nombre | Nunca |
| `handlers/commands_build.py` | `/armar` y sus botones; lock anti doble tap; encola `build_and_report` | Cambiar el flujo de `/armar` |
| `handlers/commands_calls.py` | `/llamadas` (últimas 10 + "Para devolver" + minutos del mes) | Cambiar `/llamadas` |
| `handlers/voice.py` | Botón "⏰ Lo llamo después": recordatorio a 2 h y marca el `Call` | Cambiar la demora del recordatorio |
| `handlers/natural.py` | Texto libre (`natural_text`), audio (`voice_disabled`), notas con botones `nl:` | Cambiar cómo responde a texto libre |
| `migrations/__init__.py` | Paquete vacío (no hay modelos) | — |
| `tests/` | Router, comandos, brief unificado, notificador, `/armar`, `/llamadas`, lenguaje natural, alertas de voz, comando del webhook (con `FakeOwnerBot` y respx) | — |

### 4.4 `apps/leads/` — CRM y prospección

| Archivo | Qué hace | Cuándo lo tocarías |
| --- | --- | --- |
| `models.py` | `Lead` (nombre, estado, `place_id` único opcional, rubro, localidad, teléfono, web, rating, `web_check`, `score`, `motivo`, `servicio_sugerido`, `next_action_at`, origen...), `SearchTarget` (rubro + localidad + `activo`), `Interaction` (historial). `Lead` e `Interaction` tienen `to_contract()` | Agregar un campo (hace falta migración) |
| `repository.py` | `DjangoLeadRepository` (puerto `lead_repository`): upsert por `place_id`, `pending_for_brief`, `set_status`, `save_score`, `search`, `find_by_phone`, `stale`, interacciones | Cambiar reglas del CRM |
| `places.py` | Cliente de Google Places (New): Text Search y Place Details con field mask mínima, cupo mensual, `PlacesNotConfigured`, `PlacesQuotaExceeded`, `PlacesError` | Errores de Places, cambio de campos |
| `webcheck.py` | Chequeo técnico de la web de un lead (`check_website`, `check_lead`, `check_leads`); nunca lanza por errores de red | Cambiar qué se mide de una web |
| `tasks.py` | `prospect_weekly` + `run_prospection` (búsquedas, refresco, webcheck), lock, `format_summary` | Cambiar la prospección |
| `admin.py` | El CRM: `LeadAdmin` (filtros por estado/score/rubro..., acción "Marcar descartado"), `SearchTargetAdmin` (activar/desactivar), `InteractionAdmin` | Agregar filtros o acciones al CRM |
| `apps.py` | Config (`label="leads"`) | Nunca |
| `migrations/0001_initial.py` | Tablas `Lead` e `Interaction` | Nunca (migraciones se numeran por app) |
| `migrations/0002_searchtarget.py` | Tabla `SearchTarget` | Nunca |
| `migrations/0003_seed_searchtargets.py` | Siembra 48 búsquedas (6 localidades × 8 rubros) | Nunca; para cambiar rubros usá el Admin |
| `tests/` | Repositorio (conformidad), Places (respx), webcheck (servidor HTTP local), tarea semanal | — |

### 4.5 `apps/llm/` — Claude

| Archivo | Qué hace | Cuándo lo tocarías |
| --- | --- | --- |
| `client.py` | `AnthropicLLMClient` (puerto `llm_client`): `complete`, `score_leads_batch`, `collect_batch`, `generate_content`; `choose_model` (Sonnet→Haiku→`BudgetExceeded`), prompt caching, `allow`/`track` | Errores con la API de Anthropic |
| `pricing.py` | Precios por millón de tokens (`PRICES`), ids de modelo (`MODEL_IDS`: `claude-haiku-4-5`, `claude-sonnet-5`), `cost_usd` | **Si Anthropic cambia precios o modelos** |
| `tokens.py` | Estima tokens/costo antes de llamar (chars/3 + overhead, peor caso) para `costs.allow()` | Casi nunca |
| `scoring.py` | Carga y versiona prompts (`Prompt`, encabezado `version`), arma el payload de cada lead, valida respuestas con pydantic | Cambiar el formato del score |
| `content.py` | Generación de `content.json`: prompt por plantilla + schema, anti-invención (`sanitize`), `[COMPLETAR]` | Cambiar cómo se genera el contenido |
| `tasks.py` | `score_pending` y `collect_scores`, vencimiento de batches (29 h) | Cambiar la puntuación |
| `models.py` | `ScoreBatch` (batch_id, lead_ids, estado `abierto`/`cerrado`/`fallido`, contadores) | Casi nunca |
| `admin.py` | `ScoreBatch` en solo lectura | Nunca |
| `apps.py` | Config (`label="llm"`) | Nunca |
| `migrations/0001_initial.py` | Tabla `ScoreBatch` | Nunca |
| `prompts/score_lead.md` | Prompt de puntuación (v2): 0–100 y servicio sugerido | **Afinar qué leads te interesan** (subí `version`) |
| `prompts/content_landing.md`, `content_bot_whatsapp.md`, `content_recepcionista.md` | Prompts para generar el contenido de cada plantilla | Cambiar el tono o las reglas del contenido |
| `tests/` | Cliente con SDK falso, precios, scoring, contenido (fixtures grabadas a mano), tareas | — |

### 4.6 `apps/voice/` — Vapi *(eliminado)*

*Eliminado el 2026-11-08: esta parte del sistema ya no existe (ver `docs/CONTEXTO.md`).*

### 4.7 `apps/factory/` — Fábrica *(eliminado)*

*Eliminado el 2026-11-08: esta parte del sistema ya no existe (ver `docs/CONTEXTO.md`).*

### 4.8 `apps/personal/` — Notion, Calendar y voz local

| Archivo | Qué hace | Cuándo lo tocarías |
| --- | --- | --- |
| `context.py` | `NotionPersonalContext` (puertos `personal_context` y `personal_writer`): `today_items` (Notion + Calendar), `week_deadlines` (Notion), `add_item` | Cambiar qué entra en "Hoy" |
| `notion.py` | Lectura de las bases de Notion (`NotionSource` activas): query por fecha, parseo, caché 10 min, `clear_cache()` | Si el brief no muestra cosas de Notion |
| `notion_write.py` | Escritura **solo creación** en Notion: `NotionWriter.add_item`, `CreateOnlyNotionClient` con lista blanca, alias de bases (`agenda`, `idea`, `facu`...) | Si no puede anotar recordatorios/ideas |
| `calendar.py` | `GoogleCalendar` (puerto `calendar`): OAuth por copiar/pegar, token cifrado con Fernet, `is_available` (franja + freeBusy), `create_event`, `events_for_day`; `CALENDAR_SLOTS` | Errores de Google, cambiar disponibilidad |
| `voice.py` | Clientes HTTP de `stt` y `tts`: `transcribe`, `speak`, `VoiceError` (hoy sin uso desde el bot: voz apagada) | Solo si reactivás la voz |
| `models.py` | `NotionSource` (base de Notion: id, propiedades título/fecha/estado, `estados_hechos`, `activo`, `escribible`, `orden`) y `GoogleCredential` (refresh token cifrado) | Casi nunca |
| `admin.py` | `NotionSource` editable (limpia la caché al guardar) y `GoogleCredential` solo lectura | **Acá cargás los ids de las bases de Notion** |
| `apps.py` | Config (`label="personal"`) | Nunca |
| `management/commands/google_calendar_auth.py` | Autoriza Google Calendar: sin argumentos imprime la URL; `--code '<URL>'` guarda el token; `--check` prueba un freeBusy | Al autorizar o reautorizar Calendar |
| `management/commands/voice_selftest.py` | Prueba tts → .ogg → stt y mide el tiempo (`--text`, `--keep`) | Solo con la voz local activa |
| `migrations/0001_initial.py` | Tabla `NotionSource` | Nunca |
| `migrations/0002_seed_notionsources.py` | Siembra Académico, Compromisos y agenda, Trabajo, Rutina y hábitos (sin id, inactivas) | Nunca |
| `migrations/0003_googlecredential.py` | Tabla `GoogleCredential` | Nunca |
| `migrations/0004_notionsource_escribible_ideas.py` | Campo `escribible` y siembra de "Ideas" | Nunca |
| `voice_local/compose.voice.yml` | Servicios `stt` y `tts` (profile `voice`), volumen `voice_models`, healthchecks | Reactivar/ajustar la voz local |
| `voice_local/stt/app.py`, `Dockerfile`, `requirements.txt` | FastAPI + faster-whisper: `POST /transcribe`, `GET /health` | Cambiar modelo (`WHISPER_MODEL`) |
| `voice_local/tts/app.py`, `Dockerfile`, `requirements.txt` | FastAPI + Piper + ffmpeg: `POST /speak` (.ogg Opus), `GET /health` | Cambiar voz (`PIPER_VOICE`) |
| `tests/` | Notion y Calendar con simuladores con estado sobre respx, escritura, voz local, integración con las tools de voz | — |

### 4.9 `templates_repo/` — plantillas de la Fábrica *(eliminado)*

*Eliminado el 2026-11-08: esta parte del sistema ya no existe (ver `docs/CONTEXTO.md`).*

### 4.10 `web_widget/` — widget de voz *(eliminado)*

*Eliminado el 2026-11-08: esta parte del sistema ya no existe (ver `docs/CONTEXTO.md`).*

### 4.11 `tests/` — integración

| Archivo | Qué hace |
| --- | --- |
| `tests/e2e/test_flujo_fase1.py` … `test_flujo_fase4.py` | Flujos completos por fase con los puertos reales y HTTP mockeado (Places, Anthropic, Telegram, Vapi, Notion, Calendar, Cloudflare) |
| `tests/e2e/conftest.py`, `fixtures/` | Utilidades y respuestas grabadas |
| `tests/e2e/smoke_fase1.py` | Corrida real mínima de Fase 1 (gasta centavos; se corre con `manage.py shell`) |
| `tests/e2e/resumen_llamadas.py`, `test_resumen_llamadas.py`, `planilla_llamadas_fase2.csv` | Planilla y resumen de las 20 llamadas de prueba de la Fase 2 |

---

## 5. Datos

### 5.1 Modelos por app

| App | Modelos | Notas |
| --- | --- | --- |
| `costs` | `ApiCost` | Un gasto de API (`proveedor`, `concepto`, `usd`, `metadata`). Solo se crea con `costs.track()`. |
| `leads` | `Lead`, `Interaction`, `SearchTarget` | `Interaction.lead` es FK a `Lead` (`CASCADE`). `Lead.place_id` es único pero puede ser nulo (leads manuales o de voz). `Lead.web_check` es JSON. |
| `llm` | `ScoreBatch` | Guarda `lead_ids` (JSON) sin FK. |
| `voice` | `VapiAssistant`, `Call` | `Call.lead_id` es un **entero**, no FK: se maneja por el puerto `lead_repository`. |
| `factory` | `Deliverable` | `lead_id` entero, sin FK. `content` y `pendientes` (lista de rutas con `[COMPLETAR]`) son JSON. |
| `personal` | `NotionSource`, `GoogleCredential` | `GoogleCredential` guarda una sola fila (pk=1) con los tokens cifrados con Fernet. |
| `bot` | — | Sin modelos. |

Las apps no se referencian con FKs entre sí a propósito (regla de contratos): por eso
`Call.lead_id`, `Deliverable.lead_id` y `ScoreBatch.lead_ids` son enteros.

Relaciones de negocio:

```
SearchTarget --(busca en Places)--> Lead --< Interaction (notas, estados, llamadas, callbacks)
Lead --(score, servicio_sugerido)--> brief y /pendientes
Lead ..(lead_id)..> Call (voz)         Lead ..(lead_id)..> Deliverable (Fábrica)
ScoreBatch ..(lead_ids)..> Lead
NotionSource --(lee/escribe)--> páginas de Notion (Hoy, Esta semana, Ideas, Compromisos)
GoogleCredential --> Google Calendar (freeBusy, eventos, "Llamar a ...")
ApiCost <-- costs.track() desde llm, leads (Places), voice
```

Estados de un lead (`LeadStatus`): `nuevo` → (puntuado) `sugerido` → `contactar` /
`descartado` / `mas_tarde` → `contactado` → `reunion` → `cliente`. Los cambios por botón dejan una
`Interaction` de tipo `estado`.

### 5.2 Dónde se guarda cada cosa

| Dato | Dónde | Sobrevive a `docker compose down` |
| --- | --- | --- |
| Todos los modelos de arriba | Postgres, volumen `pgdata` | Sí (**se pierde con `down -v`**) |
| Colas de Celery, caché de Django (locks de `/armar` y prospección, notas pendientes de lenguaje natural, cachés de Notion y Calendar, contadores) | Redis, volumen `redisdata` | Sí (se pierde con `down -v`) |
| Builds de la Fábrica (`builds/<lead>-<fecha>/`) | Carpeta `builds/` del repo (ignorada por git), compartida entre `worker` y `builder` | Sí (está en tu disco) |
| Cachés de npm del builder | Volumen `factory_npm_cache` | Sí |
| Modelos de Whisper y Piper | Volumen `voice_models` | Sí |
| Claves y configuración | `.env` (nunca se commitea) | Sí |
| Planificación del beat | `/tmp/celerybeat-schedule` dentro de `beat` | No (no importa) |
| Previews de landings | Cloudflare Pages (proyectos `jv-...`), se borran a los 60 días | Externo |
| Agenda, ideas, recordatorios | Notion y Google Calendar (Jarvis no los replica) | Externo |
| Audio de las llamadas | Vapi (Jarvis solo guarda las URLs 30 días) | Externo |

Backup mínimo: volumen `pgdata` (por ejemplo `docker compose exec postgres pg_dump -U jarvis jarvis`),
`.env` y la carpeta `builds/` si te importan.

---

## 6. Estado actual y decisiones vigentes

Estado al momento de escribir esta guía (todas las tareas del plan están integradas en la rama
`integracion`; varias quedaron `hecha_parcial` porque faltan claves y pruebas reales; ver
`docs/COLA.md` y `PENDIENTES_ULISES.md`):

- **Voz local apagada.** `stt` y `tts` están en el profile `voice`; no arrancan con
  `docker compose up -d`. El código de `apps/personal/voice.py` y los servicios se conservan
  para reactivarlos con `docker compose --profile voice up -d`. Motivo (decisión de Ulises): no
  hay servidor todavía y un VPS de 4 GB queda justo para Whisper/Piper. No confundir con la voz de **Vapi** (el
  widget de la web del estudio), que es otra cosa y no depende de `stt`/`tts`.
- **4.T2 es solo texto.** El lenguaje natural funciona con mensajes de texto. Un audio o nota
  de voz recibe "La voz está desactivada por ahora"; no existe `/voz on` y no se llama a
  `transcribe` ni a `speak`. Falta medir el criterio "8 de 10" con mensajes reales.
- **Brief de lunes a viernes a las 07:30** (hora de Córdoba), `daily_brief` en
  `CELERY_BEAT_SCHEDULE`. Los fines de semana no hay brief.
- **Todavía no hay servidor** (el VPS está decidido, falta contratarlo). Todo se probó en la máquina de desarrollo y con HTTP mockeado.
  Tampoco hay claves reales cargadas ni túnel creado; el orden sugerido está en
  `PENDIENTES_ULISES.md` (la guía `01-puesta-en-marcha.md` lo ordena de lo más simple a lo más
  complejo).
- **Riesgo abierto: hash de assets de Cloudflare Pages.** `apps/factory/pages.py::asset_hash`
  calcula el hash de cada archivo con **sha256** (`sha256(base64(contenido) + extensión)[:32]`),
  pero `wrangler` usa **blake3** con la misma entrada (blake3 no está en `requirements.txt`). El
  hash es la clave del asset; si Cloudflare lo recalcula y no coincide, la subida se rechaza y
  el `Deliverable` queda con `error` "No se pudo subir el preview a Cloudflare Pages: ...".
  La Direct Upload real **nunca se probó** (solo está testeada con Cloudflare mockeado). Si
  falla en la primera corrida real, ahí está el arreglo (agregar `blake3` y cambiar
  `asset_hash`).
- **Pregunta abierta: dónde caen los recordatorios.** Un "recordame el TP del jueves" crea la
  página en **"Compromisos y agenda"**, no en **"Académico"**: 4.T2 mapea `recordatorio` →
  "Compromisos y agenda" e `idea` → "Ideas" (`BASE_BY_INTENT` en `apps/bot/natural.py`);
  "Académico" solo lo lee el brief. Si querés que los TP vayan a Académico hay que enseñarle esa
  intención a Haiku (cambio en `apps/bot/natural.py`). Se dejó como está y no se marcó como bug
  (`docs/decisiones.md`, `[4.Q]`).
- Otras cosas sin verificar contra el servicio real (anotadas en `PENDIENTES_ULISES.md`): los
  precios de `apps/llm/pricing.py`, algunos nombres de campo de la API de Vapi al subir el
  asistente, Lighthouse de la landing, el flujo n8n con WhatsApp real y las 20 llamadas de prueba.
- Límites conocidos de diseño: la búsqueda de leads distingue acentos (`Juarez` no encuentra
  `Juárez`), `costs.allow()` no es atómico entre procesos, y el lenguaje natural corre dentro del
  request del webhook (con el `gunicorn` de compose sin `--timeout`, o sea el default de 30 s).
