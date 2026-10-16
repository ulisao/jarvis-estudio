# Cola de tareas

Solo edita el Despachante. Estados: `pendiente`, `en_curso`, `hecha`, `hecha_parcial`,
`fallida`, `bloqueada_dependencia`.

| Tarea | Agente | Depende de | Estado | Rama | Nota |
| --- | --- | --- | --- | --- | --- |
| 0.1 Esqueleto y compose | Arquitecto | — | hecha | fase0/arquitecto/0.1 | 20 tests |
| 0.2 Guard de presupuesto | Arquitecto | 0.1 | hecha | fase0/arquitecto/0.2 | 22 tests |
| 0.3 Contratos | Arquitecto | 0.1 | hecha_parcial | fase0/arquitecto/0.3 | 46 tests; revisar CONTRATOS.md |
| 0.4 Túnel | Arquitecto | 0.1 | hecha_parcial | fase0/arquitecto/0.4 | falta token y curl externo |
| 1.D1 Modelos CRM | Datos | 0.2, 0.3 | hecha | fase1/datos/1.D1 | 41 tests |
| 1.D2 Cliente Places | Datos | 1.D1 | hecha_parcial | fase1/datos/1.D2 | 18 tests; falta clave de Places |
| 1.D3 Chequeo de webs | Datos | 1.D1 | hecha | fase1/datos/1.D3 | 26 tests |
| 1.D4 Job semanal | Datos | 1.D2, 1.D3 | hecha | fase1/datos/1.D4 | 20 tests |
| 1.I1 Cliente Anthropic | IA | 0.2, 0.3 | hecha_parcial | fase1/ia/1.I1 | 24 tests; falta clave y confirmar precios |
| 1.I2 Puntuación Batch | IA | 1.I1 | hecha | fase1/ia/1.I2 | 32 tests |
| 1.I3 Job de puntuación | IA | 1.I2 | hecha | fase1/ia/1.I3 | 13 tests; prompt v2 |
| 1.T1 Bot base | Telegram | 0.3 | hecha_parcial | fase1/telegram/1.T1 | 45 tests; falta bot real en BotFather |
| 1.T2 Brief diario | Telegram | 1.T1 | hecha | fase1/telegram/1.T2 | 22 tests |
| 1.T3 Comandos | Telegram | 1.T1 | hecha | fase1/telegram/1.T3 | 29 tests |
| 1.Q Integración F1 | QA | 1.D4, 1.I3, 1.T2, 1.T3 | hecha_parcial | fase1/qa/1.Q | e2e en verde; falta corrida real |
| 2.V1 Asistente Vapi | Voz | 0.2, 0.3 | hecha_parcial | fase2/voz/2.V1 | 16 tests; falta clave Vapi y sync |
| 2.V2 Webhook y tools | Voz | 2.V1 | hecha | fase2/voz/2.V2 | 45 tests |
| 2.V3 Registro de llamadas | Voz | 2.V2, 1.D1 | hecha | fase2/voz/2.V3 | 19 tests |
| 2.V4 Widget web | Voz | 2.V2 | hecha_parcial | fase2/voz/2.V4 | 25 tests node; falta llamada real desde el celular |
| 2.T1 Avisos de voz | Telegram | 1.T1 | hecha | fase2/telegram/2.T1 | 18 tests |
| 2.T2 `/llamadas` | Telegram | 1.T1, 2.V3 | hecha | fase2/telegram/2.T2 | 12 tests |
| 2.Q Integración F2 | QA | 2.V3, 2.V4, 2.T1, 2.T2 | hecha_parcial | fase2/qa/2.Q | e2e en verde; faltan 20 llamadas reales |
| 2.V5 Robustez de callbacks (agregada por el Despachante, gaps de 2.Q y 4.P2) | Voz | 2.V3, 4.P2 | hecha | fase2/voz/2.V5 | tests en test_callbacks.py; botón conectado por el Despachante |
| 3.F1 Plantilla landing | Fábrica | 0.1 | hecha_parcial | fase3/fabrica/3.F1 | falta Lighthouse (sin Chrome) |
| 3.F2 Plantilla bot WhatsApp | Fábrica | 0.1 | hecha_parcial | fase3/fabrica/3.F2 | import en n8n OK; falta revisión en su n8n |
| 3.F3 Plantilla recepcionista | Fábrica | 2.V1 | hecha | fase3/fabrica/3.F3 | 9 tests node + pytest |
| 3.I1 Generación de contenido | IA | 1.I1, 3.F1, 3.F2 | hecha | fase3/ia/3.I1 | 28 tests |
| 3.F4 Builder y preview | Fábrica | 3.F1, 3.I1, 1.D1 | hecha_parcial | fase3/fabrica/3.F4 | 36 tests; falta token de Pages y corrida real |
| 3.T1 `/armar` | Telegram | 1.T1, 3.F4 | hecha_parcial | fase3/telegram/3.T1 | 156 tests en apps/bot; falta /armar real |
| 3.Q Integración F3 | QA | 3.F4, 3.T1 | hecha_parcial | fase3/qa/3.Q | 15 e2e nuevos; faltan 3 /armar reales; riesgo hash de assets (sha256 vs blake3) |
| 4.P1 Lectura de Notion | Personal | 0.3 | hecha_parcial | fase4/personal/4.P1 | 47 tests; falta integración y token de Notion |
| 4.P2 Calendario | Personal | 0.3 | hecha_parcial | fase4/personal/4.P2 | 62 tests; falta OAuth en Google Cloud |
| 4.P3 Escritura en Notion | Personal | 4.P1 | hecha_parcial | fase4/personal/4.P3 | 148 tests en apps/personal; falta id de la base Ideas |
| 4.P4 Voz local | Personal | 0.1 | hecha | fase4/personal/4.P4 | 18 tests; selftest real OK; apagada por defecto (profile `voice`) |
| 4.T1 Brief unificado | Telegram | 1.T2, 4.P1, 4.P2 | hecha | fase4/telegram/4.T1 | 173 tests en apps/bot; beat a 07:30 aplicado por el Despachante |
| 4.P5 Eventos de calendario en "Hoy" (agregada por el Despachante, gap de 4.T1) | Personal | 4.P1, 4.P2 | hecha | fase4/personal/4.P5 | 160 tests en apps/personal; "Hoy" = Notion + Google Calendar |
| 4.T2 Lenguaje natural por texto (alcance reducido: sin audio ni `/voz on`, ver decisiones.md) | Telegram | 1.T1, 1.I1, 4.P3 | hecha_parcial | fase4/telegram/4.T2 | 192 tests en apps/bot; falta medir 8/10 con mensajes reales |
| 4.Q Integración final (con texto en vez de audio) | QA | 4.T1, 4.T2, 4.P5 | hecha_parcial | fase4/qa/4.Q | 39 e2e nuevos (898 en total); falta checklist legal a mano y prueba con claves reales |

### Arreglos (gaps encontrados al documentar, `odd/tasks/guia-usuario.md`)

| Tarea | Agente | Depende de | Estado | Rama | Nota |
| --- | --- | --- | --- | --- | --- |
| 2.V6 Resolver callbacks pendientes | Voz | 2.V5 | hecha | fase2/voz/2.V6 | 4 tests; acción de admin + `resolve_callback`; botón de Telegram necesita `CallLog.resolve_callback` en contratos (propuesta en el reporte). Nota original: `Call.callback_pendiente` nunca vuelve a `False` y "Para devolver" crece sin fin. Hace falta una forma de marcarlo resuelto (acción en el admin y, vía contrato si hace falta, botón "Ya lo llamé" en Telegram) |
| 3.F5 Limpieza de `builds/` | Fábrica | 3.F4 | hecha | fase3/fabrica/3.F5 | 11 tests; retención `BUILDS_RETENTION_DAYS` (default 60). Nota original: `builds/` nunca se limpia localmente y cada build deja su `node_modules`. Borrar `node_modules` al terminar el build y purgar carpetas viejas junto con `purge_old_previews` |
| 4.P6 Distinguir "vacío" de "falló" en Notion/Calendar | Personal | 4.P5 | hecha | fase4/personal/4.P6 | Mergeada con 4.Q2 (50cff3f). **Antes, rehacer (d10cc6d):** "Hoy" quedó todo-o-nada y rompe 2 e2e de `test_flujo_fase4.py`. Criterio: si fallan Notion y Calendar, levantar `PersonalReadError`; si falla una sola, devolver lo de la otra más un `Item` "⚠️ No pude leer el calendario" / "⚠️ No pude leer Notion"; `week_deadlines` sigue levantando si falla Notion. Sin tocar contratos ni `apps/bot`. Por diseño, `test_brief_sin_notion_sigue_con_el_calendario_y_el_crm` pasa a esperar "No pude leer los vencimientos" en vez de "Sin vencimientos…": ese ajuste es de QA. Nota original: Las fallas de lectura se loguean y devuelven `[]`, así el brief dice "Nada agendado" en vez de "⚠️ No pude leer…". Propagar el error para que 4.T1 lo muestre (el brief ya degrada por sección) |
| 4.T3 Lenguaje natural fuera del request | Telegram | 4.T2 | hecha | fase4/telegram/4.T3 | 9 tests; texto libre por `process_natural_text.delay`, dedup por update_id + hash. Nota original: La clasificación con Haiku corre dentro del webhook y gunicorn corta a los 30 s (sin `--timeout`). Encolarla en Celery y responder 200 enseguida |
| 1.T4 Test del gasto dependiente de la fecha | Telegram | 1.T2 | hecha | fase1/telegram/1.T4 | c3f5f18; suite 924 passed. `apps/bot/tests/test_brief.py::test_sin_leads_mensaje_corto_con_gasto` falla desde el 1/10: es el único del archivo sin `@freeze_time(NOW)`, así `costs.track` guarda el gasto en octubre y el brief de `NOW` (28/09) suma septiembre (USD 0,00). Agregar `@freeze_time(NOW)` y verificar que no queden otros tests que dependan de la fecha real |
| 4.Q2 Ajustar e2e a la degradación parcial de 4.P6 | QA | 4.P6 | hecha | fase4/qa/4.Q2 | 45b70ab; 2 e2e ajustados. Rama sale de `fase4/personal/4.P6` (50cff3f) y se mergea junto. `test_brief_sin_google_sigue_con_notion` y `test_brief_sin_notion_sigue_con_el_calendario_y_el_crm` esperan el comportamiento viejo; pasar a esperar el aviso "⚠️ No pude leer …" en Hoy y "No pude leer los vencimientos" si cae Notion |

### Fase 5 — Estética del negocio (Instagram + landing componible)

Decidido con Ulises el 2026-10-15 (ver `docs/CONTEXTO.md` y `docs/decisiones.md`). Sin spec en
`docs/fases/`: esta sección es la spec. Flujo: brief → Ulises manda `/ig <lead> @usuario` →
Apify trae bio y últimos ~9 posts → Haiku mira las fotos y guarda un **perfil de marca** en el
lead → `/armar landing <lead>` usa el perfil para elegir variantes, paleta y tono. Sin
Instagram, `/armar` funciona igual que hoy. Reglas que no cambian: nunca inventar datos del
comercio, `noindex`, contraste AA, todo gasto por `core.costs`. Las fotos de Instagram son del
comercio: se usan para analizar la estética; mostrarlas en la landing es opcional y apagado por
defecto (`usar_fotos_ig`), para el borrador final hace falta permiso del dueño.

| Tarea | Agente | Depende de | Estado | Rama | Nota |
| --- | --- | --- | --- | --- | --- |
| 5.0 Contratos de Fase 5 | Arquitecto | — | en_curso | fase5/arquitecto/5.0 | `Lead` gana `instagram: str` y `brand_profile: dict` (vacío = sin analizar); `LeadRepository.set_instagram(id, usuario)` y `save_brand_profile(id, perfil)`; dataclasses `InstagramProfile` (usuario, bio, seguidores, posts[{imagen_url, caption}]) y `BrandProfile` (paleta [#RRGGBB], estilo_fotos, tono, destacados, palabras_clave); puerto nuevo `InstagramSource.fetch(usuario) -> InstagramProfile` (errores: `InstagramNotFound`, `InstagramPrivate`); `LLMClient.analyze_brand(lead_context, imagenes: list[bytes]) -> BrandProfile`; proveedor `apify` en `core.costs` (tope 9); setting `APIFY_TOKEN`. Fakes, registry, conformance y `docs/CONTRATOS.md` |
| 5.F1 Landing componible | Fábrica | — | en_curso | fase5/fabrica/5.F1 | Rediseño de `templates_repo/landing` sin depender de 5.0: componentes en vez de un solo `page.js`; variantes de hero (foto a sangre / dividido / tipográfico), servicios (tarjetas / lista / grilla con íconos), galería, reseñas destacadas y CTA de WhatsApp fijo; 3–4 pares tipográficos auto-alojados; fotos de stock por rubro (8 rubros del seed, 3–5 c/u, licencia libre tipo Unsplash, WebP optimizado, `CREDITOS.md`). `schema.json` gana `diseno` {hero, servicios, tipografia, estilo} y `galeria` opcionales con defaults: un `content.json` viejo sigue compilando. Lighthouse móvil ≥ 90 en las 4 categorías. Parte humana: aprobar las fotos y, si quiere, pasar 3–5 referencias de diseño |
| 5.D1 Instagram vía Apify y datos del lead | Datos | 5.0 | pendiente | fase5/datos/5.D1 | Migración 0004 (`instagram`, `brand_profile`); métodos del repo; `apps/leads/instagram.py` con el estilo de `places.py` (httpx, `costs.allow/track("apify", ...)`, errores tipados), actor oficial de Instagram de Apify, máx. 9 posts, descarga de imágenes con tope de tamaño; tests con respx y fixtures, cero llamadas reales |
| 5.I1 Análisis de estética con Haiku | IA | 5.0 | pendiente | fase5/ia/5.I1 | `analyze_brand` con visión (imágenes en base64, no URLs del CDN de Instagram), salida JSON validada, sin inventar rubro/servicios que no se vean; costo registrado como `anthropic:haiku`; prompt en `apps/llm/prompts/brand_profile.md` |
| 5.I2 Prompt de landing usa perfil y variantes | IA | 5.0, 5.F1 | pendiente | fase5/ia/5.I2 | `content_landing.md` recibe `brand_profile` y el nuevo `schema.json`: elige `diseno`, toma la paleta del perfil (si no hay, la elige como hoy) y escribe con el tono del negocio; tests de que sin perfil el resultado no cambia de forma |
| 5.F2 Builder pasa el perfil y fotos | Fábrica | 5.F1, 5.I2, 5.D1 | pendiente | fase5/fabrica/5.F2 | `lead_context` incluye `brand_profile`; fotos de stock del rubro por defecto; fotos de Instagram solo con `usar_fotos_ig` |
| 5.T1 Comando `/ig` | Telegram | 5.D1, 5.I1 | pendiente | fase5/telegram/5.T1 | `/ig <lead id o nombre> @usuario` (misma búsqueda que `/armar`); encola fetch + análisis en Celery; responde con el resumen del perfil (paleta, tono, destacados) y el costo; errores claros (cuenta privada, no existe, sin presupuesto); en el brief, recordatorio corto de `/ig` |
| 5.Q Integración Fase 5 | QA | 5.T1, 5.F2 | pendiente | fase5/qa/5.Q | e2e con fakes: `/ig` → perfil → `/armar landing` usa paleta y variantes; sin Instagram, igual que hoy; cuenta privada → mensaje y `/armar` sigue andando |
