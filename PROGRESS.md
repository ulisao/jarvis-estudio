# Progreso — Jarvis del Estudio

Lo mantiene el Despachante. Una entrada de 3–5 líneas por tarea.

## Fase 0 — Fundaciones

### 0.1 Esqueleto y compose — hecha (`fase0/arquitecto/0.1`)
- Django 5.2 con paquete `core/` (settings base/dev/prod/test), 6 apps vacías en `apps/`, compose con web/worker/beat/postgres/redis.
- `core.settings.test`: SQLite en memoria + Celery eager + claves externas vacías; tests con `docker compose run --rm --no-deps web pytest` (20 en verde).
- Verificado `docker compose up -d --wait` con los 5 servicios sanos y `/admin/login/` 200.
- Asumido: whitenoise para estáticos, DRF `IsAdminUser` por defecto, `web` solo en 127.0.0.1. Ver `docs/decisiones.md` [0.1].

### 0.2 Guard de presupuesto — hecha (`fase0/arquitecto/0.2`)
- App `core.costs` con modelo `ApiCost` (admin solo lectura) y API `allow`/`track`/`month_total`/`month_by_provider`, mes calendario en hora de Córdoba.
- Claves: `anthropic:haiku` (techo USD 10), `anthropic:sonnet`, `anthropic` (= sonnet), `google_places`, `vapi` (techo USD 9).
- Asumido: sin lock entre `allow` y `track` (el margen 9→10 absorbe carreras); `track` registra aunque supere el techo.
- 22 tests (escenarios 8,99/9,00/9,99/10,00, cambio de mes, admin solo lectura).

### 0.3 Contratos — hecha_parcial (`fase0/arquitecto/0.3`)
- `core/contracts/{types,ports,fakes,registry,conformance}.py` + `docs/CONTRATOS.md`. 46 tests nuevos.
- Ampliado respecto del doc: `LeadRepository` con search/list_by_status/interacciones/save_score/find_by_phone/stale; puertos nuevos `CallLog` y `PersonalWriter`; `generate_content` devuelve `GeneratedContent`; `ServiceBuilder.estimate_usd`.
- Implementaciones reales se enchufan con `settings.JARVIS_PORTS` (vacío = fakes). Solo el Despachante edita ese dict.
- Pendiente humano: revisar `CONTRATOS.md` (no bloquea).
- Despachante: `.gitattributes` con `merge=union` para `docs/decisiones.md` (todos los agentes agregan al final).

### 0.4 Túnel — hecha_parcial (`fase0/arquitecto/0.4`)
- Servicio `cloudflared` (2025.8.1) en el compose bajo `profiles: ["tunnel"]` (`docker compose --profile tunnel up -d`); `/healthz` → 200 `{"status":"ok"}`.
- Middleware que devuelve 404 en `/admin*` si el request viene por Cloudflare (`Cf-Ray`/`Cf-Connecting-Ip`), salvo `ADMIN_VIA_TUNNEL=true`.
- El host de `PUBLIC_BASE_URL` se suma solo a `ALLOWED_HOSTS` y `CSRF_TRUSTED_ORIGINS`. Documentado en `CLAUDE.md` (sección "Túnel público").
- Falta: crear el túnel, token en `.env` y `curl` desde afuera → PENDIENTES.

## Fase 1 — Prospector + brief

### 1.D1 Modelos CRM — hecha (`fase1/datos/1.D1`)
- Modelos `Lead` e `Interaction` (conversión a/desde dataclasses del contrato); `place_id` único y nullable; `telefono_normalizado` indexado.
- `DjangoLeadRepository` pasa la misma suite de conformidad que el fake (41 tests en `apps/leads`). Registrado en `JARVIS_PORTS`.
- Admin: filtros por estado/rubro/localidad/rango de score/origen/servicio, orden por score, acción "Marcar descartado" (deja Interaction de tipo `estado`).
- Ojo: `search` distingue acentos ("Juarez" no encuentra "Juárez"). Candidato a mejora con `unaccent` en Postgres.

### 1.D2 Cliente Places — hecha_parcial (`fase1/datos/1.D2`)
- `apps/leads/places.py`: Text Search (New) con la field mask mínima y Place Details para refrescar; `run_search`, `run_targets`, `refresh_place`.
- Cupo propio de 900 requests/mes contando filas de `ApiCost` (`google_places`, usd 0 dentro del tier gratis) + `costs.allow()`; si no alcanza, `PlacesQuotaExceeded` (subclase de `BudgetExceeded`).
- `SearchTarget` en el admin con semilla de 48 búsquedas (Marcos Juárez, Leones, General Roca, Monte Buey, Saira, Camilo Aldao × 8 rubros). Dos corridas con la fixture no duplican leads.
- Riesgo: búsquedas + refrescos comparten el cupo; ~206 búsquedas/mes dejan lugar para refrescar ~690 leads. Despachante: `PLACES_MONTHLY_REQUEST_LIMIT`/`PLACES_MAX_PAGES` en settings y `.env.example`.

### 1.D3 Chequeo de webs — hecha (`fase1/datos/1.D3`)
- `apps/leads/webcheck.py`: `check_website(url)` pura + `check_lead`/`check_leads` que guardan `Lead.web_check`. GET de la home, timeout 8 s, 1 reintento (timeout/conexión/5xx), UA identificable, tope 512 KB, sin crawling.
- Detecta status, https, redirección a https, viewport, tiempo, link a WhatsApp, año del footer y `social_profile` (la "web" es un Facebook/Instagram/Linktree).
- 26 tests con `http.server` local por caso + `httpx.MockTransport` para SSL/DNS/timeout; sin red real.
- Asumido: guarda escribiendo el modelo directo (el contrato no tiene `save_web_check`; propuesto si otra app lo necesita).

### 1.D4 Job semanal — hecha (`fase1/datos/1.D4`)
- `apps.leads.tasks.prospect_weekly` (dom 02:00): búsquedas de `SearchTarget` activos → refresco por `place_id` de leads de +30 días (mientras queden > 50 requests) → chequeo de web solo de lo tocado. Lock de 3 h en cache.
- Solo los leads creados quedan `nuevo`; los existentes conservan estado. Resumen de la corrida por Telegram a Ulises.
- 404 de Google al refrescar: se borran rating/reseñas/types/place_id; si estaba en etapas tempranas pasa a `descartado` (con Interaction).
- Asumido: usa `DjangoLeadRepository` directo (no el registry) porque webcheck escribe el modelo.

### 1.I3 Job de puntuación — hecha (`fase1/ia/1.I3`)
- `score_pending` (dom 04:00) y `collect_scores` (cada 30 min, no hace nada si no hay batches abiertos); modelo `ScoreBatch` en admin solo lectura; batch de +29 h → `fallido`.
- Solo pasa a `sugerido` si el lead seguía `nuevo` (respeta cambios manuales). Inválidos vuelven al domingo siguiente.
- Prompt `score_lead.md` v2 alineado con el `web_check` final de 1.D3 (`whatsapp_link`, `social_profile` = sin web propia).
- Despachante: 3 entradas nuevas en `CELERY_BEAT_SCHEDULE`; `default_score` del fake alineado con `whatsapp_link`/`social_profile`.

### 1.T3 Comandos — hecha (`fase1/telegram/1.T3`)
- `/pendientes`, `/lead <texto>` (ficha + historial, botones `ficha:<id>`), `/nota <id> <texto>`, `/gasto` (por proveedor, Haiku/Sonnet separados, requests de Places, estado del corte), `/buscar ahora` (confirmación → `send_task("apps.leads.tasks.prospect_weekly")`).
- Lógica de cambio de estado compartida con el brief (`apply_action`). Respuestas recortadas a 4096 caracteres.
- `/gasto` lee `core.costs.models.ApiCost` directo. 29 tests.

### 1.I1 Cliente Anthropic — hecha_parcial (`fase1/ia/1.I1`)
- `AnthropicLLMClient.complete()` real: `allow()` antes con estimado conservador (chars/3 + `max_tokens` completo), `track()` después con `usage` real; Sonnet sin presupuesto → Haiku (logueado); Haiku sin presupuesto → `BudgetExceeded` sin llamar a la API.
- System prompt con `cache_control: ephemeral`; precios en `apps/llm/pricing.py` (Haiku 1/5, Sonnet 2/10 por millón, cache write 1,25x, read 0,1x, batch 50%).
- Batch y `generate_content` quedan para 1.I2/3.I1 (xfail estricto). Registrado en `JARVIS_PORTS`.
- Asumido: precios tomados del doc sin verificar contra la tabla oficial → PENDIENTES.

### 1.I2 Puntuación Batch — hecha (`fase1/ia/1.I2`)
- `score_leads_batch` (Haiku, un request por lead, `custom_id` `lead-<id>`) y `collect_batch` (`BatchNotReady` hasta `ended`; valida con pydantic y descarta inválidas con conteo). Prompt versionado en `apps/llm/prompts/score_lead.md`.
- Costo registrado una vez por batch (idempotente por `batch_id`), cobrando también respuestas inválidas. Estimado: ~USD 0,03 por 50 leads.
- Respuestas grabadas armadas a mano (no de una corrida real): revisar puntajes reales en la corrida mínima de 1.Q.
- El mensaje al modelo no incluye teléfono, dirección ni place_id.

### 1.T1 Bot base — hecha_parcial (`fase1/telegram/1.T1`)
- Webhook `POST /tg/<secreto>` validado con `X-Telegram-Bot-Api-Secret-Token`; otros chats se ignoran sin ninguna llamada a Telegram (el wrapper solo sabe mandar al owner).
- `TelegramNotifier` real (httpx directo a la Bot API, sin `Application` de PTB); router propio con `@router.command/callback/message` y autodescubrimiento de `apps/bot/handlers/*.py`.
- `tel:` no se admite en botones inline: número en el texto + botón a `/tg/llamar/+<dígitos>` que redirige. Comando `set_telegram_webhook`.
- Despachante: `path("tg/", ...)` en `core/urls.py`; `JARVIS_PORTS["notifier"]` = `TelegramNotifier` (en `test.py` `JARVIS_PORTS = {}` para que los unit tests usen fakes).

### 1.T2 Brief diario — hecha (`fase1/telegram/1.T2`)
- `build_lead_brief(repo, now)` pura + `daily_brief` (Celery, nunca revienta): top 5 de `pending_for_brief(5)` con score, motivo, servicio y link a Maps; al final gasto del mes vs USD 10.
- Botones `lead:<id>:contactar|descartar|mastarde` → cambian estado (+7 días en "más tarde"), registran `Interaction` de tipo `estado` y editan el mensaje. Nada se envía a terceros.
- Despachante: `CELERY_BEAT_SCHEDULE["daily_brief"]` lun–vie 08:00 Córdoba en `core/settings/base.py`.

### 1.Q Integración F1 — hecha_parcial (`fase1/qa/1.Q`)
- `tests/e2e/` con las implementaciones reales enchufadas y todo el HTTP mockeado (respx `assert_all_mocked`): prospección → batch (in_progress/ended) → brief → "Contactar" por el webhook real → `/pendientes`.
- `ApiCost` verificado: 1 request de Places a USD 0 y batch Haiku de 3 leads a USD 0,001908 (calculado a mano desde el `usage`).
- En verde: otro chat_id no genera requests a Telegram; con USD 9,50 sigue Haiku sin Sonnet; con USD 10 no se llama a Anthropic.
- Bug encontrado y corregido por el Despachante: `/lead` leía `mobile`/`whatsapp` en vez de `viewport`/`whatsapp_link` (`apps/bot/handlers/commands_leads.py`).
- Pendiente de Ulises: corrida real mínima con `tests/e2e/smoke_fase1.py`. **Costo real: sin medir todavía.**

## Fase 2 — Voz web

### 2.V1 Asistente Vapi — hecha_parcial (`fase2/voz/2.V1`)
- `apps/voice/assistant.json` + prompt `apps/voice/prompts/assistant_system.md` (voseo, se presenta como asistente automático y avisa que graba en la primera frase, no promete precios ni plazos).
- `manage.py sync_vapi_assistant [--dry-run] [--force]`: idempotente por hash (modelo `VapiAssistant`), PATCH si existe, POST si no, recrea si lo borraron en el dashboard.
- Haiku vía Vapi, Deepgram `es`, voz Azure `es-AR-ElenaNeural`, 300 s máx., 20 s de silencio. Define las 3 tools para 2.V2 con header `X-Vapi-Secret`.
- Asumido: nombres de campos según el esquema actual de Vapi que conoce el agente (sin verificar contra la API real) → PENDIENTES.

### 2.V2 Webhook y tools — hecha (`fase2/voz/2.V2`)
- `POST /voice/webhook` validado con `X-Vapi-Secret` (`compare_digest`; sin secreto → 403) y dict de handlers por tipo de mensaje; tools `check_availability`, `request_human_now` (→ `send_urgent`), `schedule_callback` (evento + lead `contactar`/`voz` + `Interaction`).
- `GET /voice/status` para el widget: `enabled` solo con clave pública + assistant id + `allow("vapi", 0.60)`; CORS solo para `VOICE_WIDGET_ORIGINS`.
- Límite: una llamada web ya empezada no se puede rechazar; sin presupuesto las tools devuelven `SIN_SERVICIO` y el asistente deriva a WhatsApp.
- Payloads de Vapi reconstruidos (no de una llamada real): regrabar si 2.Q muestra diferencias. Despachante: `path("voice/", ...)` y 3 settings nuevas (`VOICE_WIDGET_ORIGINS`, `VOICE_WHATSAPP_URL`, `VAPI_ASSISTANT_ID`).

### 2.V3 Registro de llamadas — hecha (`fase2/voz/2.V3`)
- Modelo `Call` (admin solo lectura) + `DjangoCallLog` (misma suite de conformidad que el fake; registrado en `JARVIS_PORTS`). `lead_id` entero sin FK para no acoplar migraciones.
- `end-of-call-report` idempotente: completa el `Call`, `costs.track("vapi", ...)` una vez con el costo real, asocia lead por teléfono o crea uno en `contactar`/`voz`, e `Interaction` de tipo llamada. Después dispara `apps.bot.tasks.notify_call_summary` por nombre.
- Datos del cliente tomados de las tool-calls exitosas (Call provisional) y del `artifact.messages` del reporte.
- `purge_transcripts` diaria 03:30 borra transcripciones y grabaciones de +30 días. Despachante: beat + `call_log` en `JARVIS_PORTS`.

### 2.V4 Widget web — hecha_parcial (`fase2/voz/2.V4`)
- `web_widget/jarvis-voice.{js,css}` sin build: consulta `/voice/status` y muestra "Hablar con el asistente", el link de WhatsApp o nada (falla cerrado). El SDK de Vapi (`@vapi-ai/web@2.3.8`, jsDelivr) se carga recién al tocar, así el micrófono se pide en ese momento.
- Estados accesibles (conectando / en llamada / terminado / error), clases `jv-*`, mobile first. `demo.html` para probar desde el celular.
- Jarvis sirve los 3 archivos en `/voice/widget/<archivo>` (mismo origen que el status, publicado por el túnel en `/voice/*`).
- Falta: verificar que exista la versión del SDK y la llamada real desde el celular → PENDIENTES.

### 2.Q Integración F2 — hecha_parcial (`fase2/qa/2.Q`)
- `tests/e2e/test_flujo_fase2.py` con implementaciones reales y respx: `request_human_now` → aviso urgente → "Lo llamo después" (7200 s) → `end-of-call-report` → `Call` + `ApiCost` vapi + lead `contactar`/`voz` → resumen → `/llamadas`.
- Idempotente ante reportes repetidos. Con USD 9 se corta la voz (`/voice/status` = `presupuesto`, tools `SIN_SERVICIO` sin tocar Telegram) y el costo real se sigue registrando; con USD 8 habilitada. Webhook sin secreto → 403 sin efectos.
- Planilla `tests/e2e/planilla_llamadas_fase2.csv` + script `resumen_llamadas.py` para el veredicto < USD 0,15/min.
- Gaps: teléfono del aviso sin E.164 (corregido por el Despachante); "Lo llamo después" no marca el `Call` como pendiente (→ 2.V5).
- Pendiente de Ulises: 20 llamadas reales. **Resultado: sin medir todavía.**

### 2.V5 Robustez de callbacks — hecha (`fase2/voz/2.V5`)
- Si `create_event` falla, `schedule_callback` no pierde el pedido: igual crea el lead y la `Interaction` `callback` (`event_id=""`, `calendario_error`), avisa a Ulises "agendalo a mano" y el asistente recibe éxito.
- Tarea `apps.voice.tasks.mark_callback_pending(phone_digits)`: marca `callback_pendiente` en el `Call` más reciente (24 h) del teléfono; `handle_report` no pisa el flag. Un `derivado_ahora` ya reportado pasa a `callback_agendado`.
- Despachante: "Lo llamo después" (`apps/bot/handlers/voice.py`) la encola por nombre con `send_task`; si falla, el recordatorio igual se programa (+2 tests en `apps/bot`).

### 2.T1 Avisos de voz — hecha (`fase2/telegram/2.T1`)
- `apps/bot/voice_alerts.py`: `format_urgent` ("🔴 Quiere hablar ahora: <nombre> (<negocio>)" + 📞) y `normalize_urgent`, que `send_urgent` aplica siempre (no duplica el prefijo).
- "Lo llamo después" → recordatorio Celery a 2 h (`countdown=7200`) + `Interaction` `callback`; el recordatorio llega sin sonido y vive en Redis (se pierde si Redis reinicia sin persistencia).
- Tarea `apps.bot.tasks.notify_call_summary(call_dict)` para 2.V3, con link a la ficha en el admin (solo abre desde la LAN o con Cloudflare Access).

### 2.T2 `/llamadas` — hecha (`fase2/telegram/2.T2`)
- Últimas 10 llamadas (fecha, nombre, duración, costo, resultado, ⚠️ si pidió que lo llamen) con botón `ficha:<lead>`; arriba "Para devolver" con todos los callbacks pendientes; pie con gasto de voz del mes, minutos y aviso si la voz está cortada.
- Todo por `CallLog` del registry. `apps/bot/calls_text.py::format_pending_callbacks` queda lista para el brief de 4.T1.
- Asumido: minutos del mes sumados de `recent(500)` (propuesta opcional: `CallLog.month_stats`).

## Fase 3 — Fábrica de servicios

### 3.F1 Plantilla landing — hecha_parcial (`fase3/fabrica/3.F1`)
- Next.js 16 `output: "export"`, una página, CSS propio; contenido desde `content.json` (o `CONTENT_PATH`, o `content.example.json`), validado con ajv en `prebuild` contra `schema.json`.
- `[COMPLETAR]` admitido y resaltado; reseñas opcionales (solo las que carga Ulises); Maps embed sin API key; contraste de colores auto-corregido.
- 11 tests node + 3 pytest. Formato base compartido documentado en `templates_repo/README.md`.
- Falta: Lighthouse > 90 en móvil (no hay Chrome en el entorno) → PENDIENTES.
- Despachante: agregó `jsonschema==4.25.1` a `requirements.txt` (lo pide 3.F4).

### 3.F2 Plantilla bot WhatsApp — hecha_parcial (`fase3/fabrica/3.F2`)
- `templates_repo/bot_whatsapp/`: `schema.json` (formato base + `faqs`, `derivar_a`, `mensajes`), `flow.template.json` y `npm run render` → `dist/flow.json` (con `--estricto` falla si queda `[COMPLETAR]`).
- Flujo n8n: webhook de WhatsApp Cloud API (verificación + mensajes) → respuesta por palabras clave → Graph API; "hablar con una persona" avisa al dueño por email y pausa el bot para ese número.
- Import real probado en n8n 2.40.7 (compose de test). 11 tests node + pytest del schema. Sin secretos en el JSON.
- Falta: revisar el flujo en su n8n (parte humana). Mejora anotada: validar `X-Hub-Signature-256`.

### 3.F3 Plantilla recepcionista — hecha (`fase3/fabrica/3.F3`)
- `templates_repo/recepcionista/`: schema (formato base + `faqs`, `agenda`, `derivar_a`, `saludo`, `voz`), `npm run render` → `dist/assistant.json` para la cuenta Vapi **del cliente**.
- Derivado de 2.V1: primera frase "asistente automático de <nombre>… puede quedar grabada", Haiku, 300 s / 20 s. Sin webhook ni tools propias (solo `endCall`): deriva pasando el WhatsApp/teléfono del dueño y no reserva turnos.
- `[COMPLETAR]` nunca se lee en voz alta; no aparecen precios que no estén cargados. 9 tests node + pytest del schema.
- Verificar al entregar: snippet vigente del widget de Vapi y que Vapi acepte `claude-haiku-4-5`.

### 3.I1 Generación de contenido — hecha (`fase3/ia/3.I1`)
- `generate_content` para landing, bot_whatsapp y recepcionista con Sonnet (cae a Haiku con `economico=True`; sin Haiku → `BudgetExceeded`). Prompts `content_<kind>.md` v1; schema en el system cacheado.
- Postproceso anti-invención: reseñas siempre vacías, precios solo si están en la ficha, premios/certificaciones fuera; requeridos faltantes → `[COMPLETAR]`.
- No valida ni reintenta: lo hace 3.F4 con `previous_error`. Costo estimado ~USD 0,02 por landing.
- Despachante: contrato ampliado con `previous_error` (keyword opcional) y el fake acepta respuestas en secuencia.

### 3.F4 Builder y preview — hecha_parcial (`fase3/fabrica/3.F4`)
- `TemplateServiceBuilder` (en `JARVIS_PORTS`): contexto del lead → `generate_content` → valida con jsonschema (1 reintento con `previous_error`) → copia la plantilla a `builds/` → compila → landing sube a Cloudflare Pages (Direct Upload); bot y recepcionista guardan el JSON renderizado.
- Compila un servicio `builder` (`node:22-slim`, sin puertos) incluido desde `apps/factory/compose.builder.yml`; en tests se inyecta `compile_fn`.
- Un proyecto de Pages por borrador (`jv-<slug>-<lead>-<id>`), con `noindex` en `_headers`, `robots.txt` y meta. `purge_old_previews` diario 03:45 borra los de +60 días. Nada se envía al cliente.
- Errores posteriores a crear el registro quedan en `Deliverable.error` (estado `borrador`). A verificar en la corrida real: hash de assets (sha256 vs blake3 de wrangler).
- Despachante: contrato `ServiceBuilder.get()` + `Deliverable.error`/`build_path`; settings `BUILDS_DIR`, `FACTORY_TEMPLATES_DIR`, `FACTORY_BUILDER_URL`; beat.

### 3.T1 `/armar` — hecha_parcial (`fase3/telegram/3.T1`)
- `/armar landing|bot|recepcionista <lead>` (id, `#id` o texto; si hay varios resultados, botones para elegir) → confirmación con costo estimado y gasto del mes. Si Sonnet está cortado avisa que usa el modelo económico; si tampoco hay Haiku, no muestra el botón.
- "Sí, armar" toma un lock en la cache contra el doble tap y encola `apps.bot.tasks.build_and_report`. Esa tarea usa el `service_builder` del registry y manda el preview (o el JSON en `build_path`) con los `[COMPLETAR]` listados y "Revisalo antes de mandarlo".
- Botón "🛠 Armar <servicio sugerido>" en la ficha de `/lead`. Textos en `apps/bot/build_text.py`. 156 tests en `apps/bot`.
- Falta: `/armar` real con Fábrica y Cloudflare configurados → PENDIENTES.

## Fase 4 — Asistente personal

### 4.P1 Lectura de Notion — hecha_parcial (`fase4/personal/4.P1`)
- `NotionSource` en el admin (pegás la URL de la base y guarda el id); semilla con Académico, Compromisos y agenda, Trabajo, Rutina y hábitos, inactivas hasta tener id.
- `NotionPersonalContext` (en `JARVIS_PORTS`): `today_items()` y `week_deadlines()` (de mañana a hoy+7), caché 10 min con `clear_cache()` para 4.P3. Sin token o sin fuentes → listas vacías.
- `notion-client==2.5.0` con API 2022-06-28 (`databases/{id}/query`). Fixtures armadas a mano.
- Despachante: contrato de `week_deadlines` aclarado (desde mañana) en ports, fake, conformance y `CONTRATOS.md`.

### 4.P2 Calendario — hecha_parcial (`fase4/personal/4.P2`)
- `GoogleCalendar` (en `JARVIS_PORTS`, reemplaza al fake de la voz): httpx directo a OAuth y Calendar v3; un freeBusy por ventana de 15 días cacheado 120 s; fuera de franja no consulta.
- Token cifrado con Fernet en `GoogleCredential`; refresh automático; `manage.py google_calendar_auth` (URL → `--code` → `--check`).
- Sin credencial o con Google caído, `is_available` cae a la franja sola (la voz no se rompe); `create_event` falla con error (→ 2.V5 para no perder el callback).
- Los tests de `apps/voice` corren también contra la implementación real mockeada. Despachante: 5 settings nuevas (`GOOGLE_*`, `CALENDAR_SLOTS`).

### 4.P3 Escritura en Notion — hecha_parcial (`fase4/personal/4.P3`)
- `NotionPersonalContext` implementa también `PersonalWriter.add_item(base, titulo, fecha, notas)`; vacía la caché de lectura después de crear.
- `CreateOnlyNotionClient` con lista blanca: solo `GET /v1/databases/{id}` y `POST /v1/pages`. Cualquier otra llamada levanta `ForbiddenNotionCall` sin salir a la red (un test verifica que el código no tenga PATCH/DELETE).
- Campo `NotionSource.escribible` + base Ideas sembrada (migración 0004). La conformidad `check_personal_writer_then_context` ya no es xfail (Notion simulado con estado).
- Despachante: `JARVIS_PORTS["personal_writer"]`. Falta: id de la base Ideas → PENDIENTES.

### 4.P4 Voz local — hecha (`fase4/personal/4.P4`)
- Servicios `stt` (faster-whisper `small`, es, CPU) y `tts` (Piper `es_AR-daniela-high` + ffmpeg → .ogg Opus) en `apps/personal/voice_local/compose.voice.yml`, incluido desde `docker-compose.yml`.
- `apps/personal/voice.py`: `transcribe(path) -> str`, `speak(text) -> ogg_path`, `VoiceError`; comando `manage.py voice_selftest`. 18 tests con respx.
- Medido en la máquina de desarrollo (Ryzen 7 7730U, sin GPU): 30 s de audio transcritos en 6,2 s → queda `small`.
- Fuera: `STT_URL`/`TTS_URL` no están en `core/settings` (el código cae al entorno con el mismo default); `stt`/`tts` no están en `depends_on` del worker.

## Fase 5 — Estética del negocio (2026-10-15)

### 5.0 Contratos — hecha (`fase5/arquitecto/5.0`)
- `Lead.instagram`/`brand_profile`, `InstagramProfile`/`BrandProfile`, puerto `InstagramSource`, `LLMClient.analyze_brand` (Haiku), proveedor `apify` en `core.costs` (tope 9). Plegado en las interfaces base con 5.0b.

### 5.F1 Landing componible — hecha (`fase5/fabrica/5.F1`)
- 9 componentes; variantes de hero y servicios; 4 pares tipográficos auto-alojados; estilos claro/oscuro/cálido; 36 fotos Pexels por rubro (~2,4 MB). Lighthouse móvil 93-96 / 96-100 / 96-100 / 100 (Edge).

### 5.D1 Instagram vía Apify — hecha (`fase5/datos/5.D1`)
- `ApifyInstagramSource` (actor `apify~instagram-profile-scraper`, máx. 9 posts, USD 0,01 por corrida); migración 0004 de leads. Falta probar con token real.

### 5.I1 Análisis de estética — hecha (`fase5/ia/5.I1`)
- `analyze_brand` con Haiku y visión; ~USD 0,018 con 9 fotos; reintenta una vez si el JSON viene mal.

### 5.T1 Comando `/ig` — hecha (`fase5/telegram/5.T1`)
- `/ig <lead> @usuario` encola fetch + análisis y responde con el perfil; tip en el brief.

### 5.I2 + 5.F2 Landing usa el perfil — hechas
- Prompt v2: paleta, tono y variantes desde el perfil; postprocess y builder descartan galería remota y `diseno` inválido; la paleta rellena colores faltantes. Fotos de Instagram en la landing: diferidas.

### 5.Q Integración — hecha (`fase5/qa/5.Q`)
- 9 e2e del flujo `/ig` → `/armar landing` y los errores. Suite: 1104 passed, 1 skipped.

## Fase 6 — Landings con estilo

### 6.0 Contratos — hecha (`fase6/arquitecto/6.0`)
- `BrandProfile.fotos_utiles` (índices de fotos aptas para web) y puerto `InstagramPhotoStore` (guardar/listar fotos de IG por lead) con fake y conformance.

### 6.F1 Seis temas y modo limpio — hecha (`fase6/fabrica/6.F1`)
- `diseno.tema`: oscuro, editorial, calido, color, profesional, tipografico (de `inspo/ESTILOS.md`), 4 fuentes nuevas, AA en todos. Sin `[COMPLETAR]` visibles: el campo o la sección se omite.

### 6.F2 Fotos por sub-rubro — hecha (`fase6/fabrica/6.F2`)
- 14 juegos nuevos de Pexels (café, restaurante, hamburguesería, pizzería, heladería, bar, cosmética, abogados, arquitectura, bazar, suplementos, mueblería, regalería, genérico); un café ya no sale con fotos de panadería.

### 6.I1 Prompts — hecha (`fase6/ia/6.I1`)
- Landing v3 elige el tema según el Instagram (o el rubro) y usa destacados/palabras clave; brand v2 devuelve `fotos_utiles`.

### 6.D1 + 6.T1 Fotos de Instagram guardadas — hechas
- `/ig` guarda las fotos en `media/instagram/<lead>/NN.<ext>` (índice original) antes de analizarlas.

### 6.F3 Builder usa las fotos — hecha (`fase6/fabrica/6.F3`)
- Las fotos útiles van al hero y la galería (`LANDING_USAR_FOTOS_IG`, default true); sin fotos, stock del sub-rubro.

### 6.F4 Pulido — hecha (`fase6/fabrica/6.F4`)
- Grillas balanceadas por cantidad y "Sobre nosotros" sin huecos, revisado con capturas a 1280 y 360 px.

### 6.Q Integración — hecha_parcial (`fase6/qa/6.Q`)
- 16 e2e de `/ig` → `/armar landing` con fotos y tema. Suite: 1188 passed, 4 skipped. Falta la prueba con un lead real.

## Fase 7 — Composición de la landing (2026-10-19)

- 7.F1: cada tema tiene su orden de secciones y variantes (`lib/composicion.mjs`): manifiesto, banda de foto a sangre, CTA final, servicios con foto (`alternado`, `tarjetas_foto`), nosotros con foto, footer con columnas; reparto de fotos sin repetir; sin WhatsApp el CTA es Instagram (el builder inyecta `instagram`).
- 7.I1: prompt `content_landing` v4: `textos.frase`, `textos.cta_titulo`, servicios concretos y títulos con la voz de la marca.
- 7.F2: 22 juegos de stock con hero + 6 (11,4 MB); reemplazadas las fotos flojas.
- 7.Q absorbida por 8.Q. Además: el bot manda la URL del proyecto de Pages (la del deploy daba error SSL los primeros minutos).

## Fase 8 — Landing a medida (2026-10-19)

- 8.0: contrato `LLMClient.generate_landing_html(...) -> GeneratedHtml`, fake configurable, setting `LANDING_MODO` (`html` por defecto).
- 8.I1: prompt `landing_html` v1; Sonnet con visión y streaming (32k tokens) escribe un HTML autocontenido con las fotos recibidas; estimado ~USD 0,25–0,40.
- 8.F1: builder modo HTML: fotos de IG o stock (manifiesto compartido `templates_repo/landing/fotos.json`), 2–3 referencias de `inspo/`, validador (noindex, `</html>`, sin recursos externos salvo Google Fonts, srcs existentes, sin `[COMPLETAR]`), 1 reintento y respaldo a plantilla con motivo en `Deliverable.nota` (migración `factory/0002`).
- 8.T1: `/armar` dice "Landing a medida" o que usó la plantilla y por qué, y lista los datos que faltan.
- 8.Q: 9 e2e del modo HTML; e2e viejos fijan modo plantilla; estimado de la landing a USD 0,50. Suite: 1297 passed, 5 skipped. Pendiente: Pillow (con Pillow fallan e2e de fase 6 del guardado de fotos) y prueba real.


## Fase 9 — Ulisao: consultas desde la web y plan de trabajo (2026-10-21)

- 9.0: contrato `WorkPlan`, `LLMClient.generate_work_plan`, puerto `work_plan_writer`; settings `FABRICA_ACTIVA` (false), `CONSULTAS_ORIGINS`, `CONSULTAS_MAX_POR_IP_HORA`, `PLANES_MAX_POR_DIA`; app `apps/consultas` en `/api/ulisao/`. Falta `.env.example`.
- 9.C1: modelo `Consulta` (migración `consultas/0001`, admin con "Regenerar plan"), `POST /api/ulisao/consultas/` con CORS manual, límite por IP (IP solo hasheada) y tope diario; tarea `procesar_consulta`: aviso → plan → Notion → aviso con link y costo.
- 9.I1: prompt `work_plan` v1 con Sonnet (10 secciones, prompts para Claude Code por etapa); consulta como JSON escapado dentro de `<consulta>`; ~USD 0,07–0,09 por plan según `pricing.py`.
- 9.P1: `NotionWorkPlanWriter`: Markdown → bloques Notion, tandas de 100 con PATCH solo a páginas propias, propiedades filtradas por schema; fuente "Planes".
- 9.T1: `/armar`, `/ig` y botón "Armar" apagados con el flag (se evalúa al despachar); `/start` dice Ulisao.
- 9.W1: `sitio/` separado en HTML/CSS/JS sin build, chat en modo vivo, voz oculta, `_headers` con CSP, README de deploy en Pages; 14 tests node.
- 9.Q: 21 e2e. Suite: 1443 passed, 4 skipped (venv local con Python 3.14; los 5 fallos de Windows de siempre). Falta correrla en Docker y la puesta en marcha real (`PENDIENTES_ULISES.md` [9]).
- 9.W2 (2026-10-22): `#trabajos` con 6 tarjetas: hamburguesería real (anónima, pedidos con seguimiento y cocina con PIN), Reclamos urbanos (`munimj`), Monitor de precios (`scrappy`, sin link) y Simulador de inversiones; `canchaclicklanding` no va (es la landing de CanchaClick). 17 tests node.
- 9.W3 (2026-10-22): tarjeta Centro Universitario (propuesta), hamburguesería como Humo Burger (marca ficticia), sin links a proyectos en `#trabajos`; Ulisao a lo ancho. Placas de Siembra espera permiso de la empresa.
- 9.W4 (2026-10-22): tarjetas de `#trabajos` con capturas reales de los brags (webp en `sitio/img/trabajos/`); se borraron ~90 reglas CSS de mocks. Monitor de precios sigue con mock.

## Fase 11 — Panel Ulisao, salir de Notion (2026-10-27)

- 11.0: `PERSONAL_BACKEND` (`notion` | `db`), `PANEL_BASE_URL`, `NOTION_IMPORT_DBS`; con `db` los puertos personales y de planes apuntan a `apps/estudio`; `/panel` bloqueado por túnel igual que `/admin`.
- 11.E1–E3: app `apps/estudio` con Tarea, Compromiso, Idea, Proyecto, Contacto, Movimiento, PiezaContenido y PlanTrabajo; adaptadores `DbPersonalContext`/`DbWorkPlanWriter` (Académico y lo no migrado sigue leyendo de Notion); comando `importar_notion` idempotente.
- 11.P1–P4: panel en `/panel/` (Django templates + HTMX + CSS con los tokens de la web, gráficos SVG): inicio con KPIs, Leads, Consultas con el plan editable, Agenda semanal, Proyectos, Ideas, Contactos, Finanzas (ARS/USD separados), Contenido (calendario, tablero, banco y Estrategia) y Costos.
- 11.Q: 13 e2e. Suite: 1746 passed, 5 skipped (Docker). Revisado por Ulises en local; ideas para próximas versiones en `docs/IDEAS.md` y en el panel (área "Panel Ulisao").
