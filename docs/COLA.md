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
| 5.0 Contratos de Fase 5 | Arquitecto | — | hecha | fase5/arquitecto/5.0 | 7de5759; 979 passed; métodos nuevos en Protocols de extensión (`InstagramLeadRepository`, `BrandLLMClient`) hasta integrar 5.D1/5.I1; `analyze_brand` usa Haiku |
| 5.F1 Landing componible | Fábrica | — | hecha | fase5/fabrica/5.F1 | 3090e28; 27 tests node + 7 builds + 3 pytest; 36 fotos Pexels (~2,4 MB); Lighthouse móvil 93-96/96-100/96-100/100 con Edge (re-medir con Chrome); falta que Ulises apruebe fotos (genérico e inmobiliaria flojas) |
| 5.D1 Instagram vía Apify y datos del lead | Datos | 5.0 | hecha | fase5/datos/5.D1 | b7f731b; 27 tests; actor `apify~instagram-profile-scraper` verificado en docs; falta probar con token real (cuenta inexistente asumida como dataset vacío); sin Pillow no se achican imágenes |
| 5.I1 Análisis de estética con Haiku | IA | 5.0 | hecha | fase5/ia/5.I1 | 8a896df; 32 tests; ~USD 0,018 por análisis con 9 fotos |
| 5.I2 Prompt de landing usa perfil y variantes | IA | 5.0, 5.F1 | hecha | fase5/ia/5.I2 | be75d19; 10 tests; prompt landing v2; `galeria` y `diseno` inválidos se descartan en postprocess |
| 5.F2 Builder pasa el perfil y fotos | Fábrica | 5.F1, 5.I2, 5.D1 | hecha | fase5/fabrica/5.F2 | e879cba; 8 tests; galería remota descartada, paleta rellena colores faltantes; fotos de Instagram en la landing diferidas (URLs vencen + permiso del dueño) |
| 5.T1 Comando `/ig` | Telegram | 5.D1, 5.I1 | hecha | fase5/telegram/5.T1 | 4e0ceb4; 36 tests; sin confirmación previa (encola directo, lock 15 min); falta probar con token real de Apify |
| 5.Q Integración Fase 5 | QA | 5.T1, 5.F2 | hecha | fase5/qa/5.Q | 950e5c0; 9 e2e con puertos reales y HTTP mockeado; suite 1104 passed; sin bugs; falta prueba con token real de Apify |

### Fase 6 — Landings con estilo (6 temas + fotos reales)

Decidido con Ulises el 2026-10-17/18 (ver `docs/CONTEXTO.md`). Esta sección es la spec. La Fase 5
dejó la landing básica: un solo juego de fotos de stock por rubro (panadería para un café),
`[COMPLETAR]` visibles en amarillo, layout de plantilla y las fotos de Instagram nunca se muestran.
Objetivo: que cada landing salga con uno de **6 temas** diseñados a partir de `inspo/ESTILOS.md`
(mirar las imágenes de `inspo/`), con fotos que correspondan al negocio y sin marcas de
`[COMPLETAR]`. El modelo sigue devolviendo JSON (nunca HTML). Reglas que no cambian: nunca inventar
datos del comercio, `noindex`, contraste AA, todo gasto por `core.costs`, presupuesto USD 10/mes.

**Temas** (`diseno.tema`, enum fijo, todas las tareas lo usan igual): `oscuro`, `editorial`,
`calido`, `color`, `profesional`, `tipografico`. Default por rubro: gastronomia→`calido`,
ropa→`editorial`, cosmetica→`editorial`, gimnasio→`oscuro`, abogados→`profesional`,
inmobiliaria→`profesional`, arquitectura→`tipografico`, tiendas→`color`, generico→`profesional`.

**Rubros de la plantilla** (claves de `resolveRubro`): gastronomia, ropa, cosmetica, gimnasio,
abogados, inmobiliaria, arquitectura, tiendas, generico (más sub-rubros de fotos, ver 6.F2). Los
viejos (ferreteria, estetica, veterinaria, taller) pueden quedar como alias para leads existentes.

| Tarea | Agente | Depende de | Estado | Rama | Nota |
| --- | --- | --- | --- | --- | --- |
| 6.0 Contratos de Fase 6 | Arquitecto | — | hecha | fase6/arquitecto/6.0 | 9caa3dd; suite 1123 passed; puerto aparte `InstagramPhotoStore` (`registry.get_instagram_photo_store()`, port `instagram_photo_store`). Spec: `BrandProfile.fotos_utiles: list[int]` (índices 0-based de las fotos del Instagram aptas para web: fotos reales del local, producto o gente; sin flyers ni texto encima), default `[]`, en `to_dict`/conformance. Puerto nuevo de extensión para fotos de Instagram guardadas: `save_instagram_photos(lead_id, images: list[bytes]) -> list[str]` (devuelve rutas relativas, reemplaza las anteriores) y `instagram_photos(lead_id) -> list[str]` (rutas absolutas, en el orden guardado). Fakes en memoria y tests de conformance. Actualizar `docs/CONTRATOS.md` |
| 6.F1 Seis temas y modo limpio | Fábrica | — | hecha | fase6/fabrica/6.F1 | 5be7fd5; 41 tests node + test:build con los 6 temas; 4 fuentes nuevas (~95 KB); rubros nuevos usan fotos del rubro más parecido hasta 6.F2. Spec: En `templates_repo/landing`: `diseno.tema` (enum de arriba) en `schema.json` y `lib/diseno.mjs`; cada tema define tipografías (woff2 OFL autoalojadas, agregar las que hagan falta con su licencia en `LICENCIAS.md`), superficies, forma del hero, de servicios, galería, nosotros, ubicación y footer, siguiendo `inspo/ESTILOS.md` y sus referencias. `tema` manda; `hero/servicios/tipografia/estilo` quedan como overrides opcionales para no romper contenido viejo. Defaults por rubro de arriba; `resolveRubro` con los rubros nuevos (cosmetica: cosmétic, perfumer, maquillaje, skincare; abogados: abogad, estudio jurídico, legal; arquitectura: arquitect, construct, interiorismo; tiendas: bazar, suplement, regaler, muebler, deco, librer, juguet). **Modo limpio**: ningún `[COMPLETAR]` visible ni en `<title>`/meta; el campo o la sección se omite (sin WhatsApp no hay botón; sin horarios no hay bloque; sin dirección no hay mapa). `npm run validate` sigue avisando. Contraste AA en los 6 temas. Tests node por tema y `test:build` con los 6 |
| 6.F2 Fotos de stock por sub-rubro | Fábrica | 6.F1 | hecha | fase6/fabrica/6.F2 | 6f2201c; 49 tests node; 14 juegos nuevos de Pexels (~3 MB); `gastronomia/` renombrado a `panaderia/`; falta que Ulises revise fotos (suplementos y regalería flojas, "THE LAW" en abogados, hero de bazar). Spec: Juegos de fotos (hero 1600x900 + 3 de galería 800x600, webp, Pexels con créditos) para: cafe, restaurante, hamburgueseria, pizzeria, panaderia, heladeria/bar (gastronomía); ropa; cosmetica; gimnasio; abogados; inmobiliaria; arquitectura; bazar, suplementos, muebleria, regaleria (tiendas); generico (rehacer, hoy es un cartel "open"). Sub-rubro por regex sobre el texto del rubro (café no matchea panadería). Alts por juego. Mantener los juegos viejos que usan los alias. Peso total razonable (<6 MB) |
| 6.I1 Prompts: tema y fotos útiles | IA | 6.0 | hecha | fase6/ia/6.I1 | 9706585; landing v3 / brand v2; `rubro` queda como texto específico ("cafetería") para el regex de fotos; el modelo manda solo `tema` (ajuste del Despachante al mergear). Spec: Prompt `content_landing` v3: elegir `diseno.tema` según `brand_profile` (estilo_fotos, tono, paleta, palabras_clave) y, sin señales, el default del rubro; usar `destacados` y `palabras_clave` en eslogan, servicios y sobre nosotros; `rubro` normalizado a una de las claves de la plantilla. Postprocess: descartar `tema` fuera del enum. Prompt `brand_profile` v2: devolver `fotos_utiles` (índices de fotos aptas para web, máx. 6, mejor primero). Costos por `core.costs` igual que hoy |
| 6.D1 Guardar fotos de Instagram | Datos | 6.0 | hecha | fase6/datos/6.D1 | 5aeda37; archivos `NN.<ext>` con el índice original (huecos si se saltea); sin Pillow en la imagen se guardan tal cual; suite 1164 passed. Spec: Implementar el puerto de 6.0 en `apps/leads`: archivos en `MEDIA_ROOT/instagram/<lead_id>/NN.webp` (o el formato que venga), reemplazo atómico, límite de 9 fotos y ~1 MB c/u. Si hay Pillow, achicar a 1600 px; si no, guardar tal cual. Registrar en el `registry` |
| 6.T1 `/ig` guarda las fotos | Telegram | 6.0 | hecha | fase6/telegram/6.T1 | 6810908; 241 tests en apps/bot; guarda antes de analizar (sobreviven a un análisis fallido). Spec: En la tarea de `/ig` (`apps/bot/tasks.py`), después de `download_images`, llamar a `save_instagram_photos`. Si falla guardar, el análisis sigue igual (log + aviso corto). Tests con fakes |
| 6.F3 Builder usa fotos de Instagram | Fábrica | 6.0, 6.F1 | hecha | fase6/fabrica/6.F3 | 6edcd7f; 77 tests en apps/factory; suite 1174 passed; `LANDING_USAR_FOTOS_IG` en settings (default true); `/armar` ya mostraba los campos [COMPLETAR], sin cambios en apps/bot. Spec: En `apps/factory/builder.py`: si el lead tiene fotos guardadas y `brand_profile.fotos_utiles`, copiarlas al build en `public/fotos/ig/` y armar `galeria` (la primera útil es el hero) con alts genéricos; setting `LANDING_USAR_FOTOS_IG` (default `true`: el preview es `noindex` y lo ve el dueño en persona; para el borrador final hace falta su permiso). Sin fotos útiles, stock como hoy. El `Deliverable.campos_completar` lista lo que se omitió por modo limpio y el mensaje de `/armar` lo muestra (si hace falta tocar `apps/bot`, proponerlo) |
| 6.F4 Pulido visual de los temas (agregada por el Despachante, revisión con capturas) | Fábrica | 6.F2 | hecha | fase6/fabrica/6.F4 | 3ff7bc1; 52 tests node; grillas por cantidad (`data-n`), galerías balanceadas, Nosotros sin hueco. Spec: Con 4 servicios las grillas quedan 3+1 en oscuro/calido/color/profesional: usar 2x2 o 4 en fila (y 5 → 3+2 centrado). En `calido`, "Sobre nosotros" deja un hueco grande entre título y texto (alinear arriba o centrar el bloque con la foto). Revisar los 6 temas a 1280 y 360 px con capturas (Edge headless) y corregir cualquier otro desajuste de espaciado |
| 6.Q Integración Fase 6 | QA | 6.F2, 6.F4, 6.I1, 6.D1, 6.T1, 6.F3 | hecha_parcial | fase6/qa/6.Q | afcbfb3; 16 e2e; suite 1188 passed, 4 skipped; sin bugs; falta prueba real con un lead (ver PENDIENTES). Spec: e2e: `/ig` guarda fotos → `/armar landing` arma con tema elegido y fotos de IG; sin IG cae en stock del sub-rubro y tema por defecto; ningún `[COMPLETAR]` en el HTML; suite completa en verde |

### Fase 7 — Composición de la landing (que se parezca a `inspo/`)

Decidido con Ulises el 2026-10-18 al ver `jv-cafe-racer-2-3`. Esta sección es la spec. La Fase 6
dejó 6 temas que cambian colores y tipografías, pero el **esqueleto es siempre el mismo** (hero, 4
tarjetas de texto, galería, nosotros de texto, una cajita de ubicación, footer). Las referencias de
`inspo/` (mirar las imágenes, sobre todo las de `ESTILOS.md`) se ven bien por la **composición**:
bloques grandes de foto y texto alternados, fotos a sangre y a distinto tamaño, producto con foto,
una frase grande tipo manifiesto, CTA fuerte y footer con columnas. Objetivo: que cada tema tenga su
propia composición y que las fotos ocupen buena parte de la página. Reglas que no cambian: el modelo
devuelve JSON (nunca HTML), nunca inventar datos del comercio (precios, dirección, horarios), modo
limpio (sin `[COMPLETAR]` visible), `noindex`, contraste AA, `core.costs`, USD 10/mes.

**Campos nuevos de `content.json`** (todos opcionales; 7.F1 los agrega a `schema.json`, 7.I1 los
genera, ambos los usan igual):
- `instagram`: usuario sin `@` (`^[A-Za-z0-9._]{1,30}$`). Lo inyecta el builder desde `lead.instagram`
  (no el modelo). Habilita botón/link "Seguinos en Instagram" (CTA principal si no hay WhatsApp).
- `textos.frase`: frase corta tipo manifiesto (≤ 160 caracteres) con la voz de la marca.
- `textos.cta_titulo`: título de la banda de CTA final (ej. "¿Pasás a tomar algo?").

| Tarea | Agente | Depende de | Estado | Rama | Nota |
| --- | --- | --- | --- | --- | --- |
| 7.F1 Composición por tema | Fábrica | — | hecha | fase7/fabrica/7.F1 | 78ef069; 69 tests node + test:build; orden y reparto en `lib/composicion.mjs`; sin WhatsApp el CTA es Instagram; con stock (hero+3) solo 2 de 4 servicios llevan foto hasta 7.F2. Spec: En `templates_repo/landing` (+ `apps/factory/builder.py` solo para inyectar `instagram`). (1) Campos nuevos de arriba en `schema.json`/`content.example.json`. (2) Secciones nuevas: **Manifiesto** (`textos.frase` en tipografía grande), **Banda de foto a sangre** (foto full-width con frase o nombre encima), **CTA final** (`textos.cta_titulo` + botones WhatsApp / Instagram / Cómo llegar, los que existan; sin ninguno, no se muestra). (3) **Servicios con foto**: variantes `alternado` (filas foto+texto que alternan lado, como bloques editoriales), `tarjetas_foto` (tarjeta con foto arriba, precio si existe) y las actuales; con pocas fotos degradan a sin foto. (4) **Nosotros con foto** (foto grande al costado o encima). (5) **Ubicación** completa: mapa si hay dirección, horarios, botones; sin dirección ni horarios, se integra en el CTA final en vez de una cajita sola. (6) **Footer con columnas** (contacto, horarios, redes). (7) **Reparto de fotos**: un pool (galería de IG o stock) repartido entre hero, servicios, banda, nosotros y galería sin repetir la misma foto en dos lugares visibles salvo que no alcancen; la galería muestra las que sobran (sin galería si no sobran). (8) **Cada tema define su orden de secciones y la variante de cada una** siguiendo sus referencias de `inspo/ESTILOS.md` (ej. editorial: hero foto → manifiesto → servicios alternados → banda → nosotros con foto → CTA; oscuro: hero → servicios tarjetas_foto → banda con frase → galería → CTA fuerte; tipografico: nombre gigante → lista de servicios con foto → ...). Que dos temas no se vean como la misma página repintada. Overrides viejos (`hero`, `servicios`, `tipografia`, `estilo`) siguen funcionando. Tests node (orden por tema, reparto de fotos sin repetidos, degradación con 0/1/4/9 fotos, sin WhatsApp/Instagram/dirección) + `test:build` con los 6 temas + capturas Edge headless a 1280 y 390 px de los 6 temas revisadas contra `inspo/` |
| 7.I1 Prompt landing v4 | IA | — | hecha | fase7/ia/7.I1 | e328450; prompt v4; `frase` recortada a 160; `instagram` del modelo se descarta. Spec: `content_landing` v4: generar `textos.frase` y `textos.cta_titulo` con la voz de `brand_profile` (tono, palabras_clave); servicios **concretos** sacados de `destacados`/captions (ej. "Pizza a la piedra", no "Pizza artesanal: pizzas hechas en el local"), descripciones cortas con algo específico; títulos de sección (`servicios_titulo`, `galeria_titulo`, `sobre_nosotros_titulo`) con la voz de la marca en vez de genéricos; `sobre_nosotros` de 2 párrafos cortos. Nunca precios, dirección ni horarios inventados. No generar `instagram` (lo pone el builder). Postprocess: recortar `frase` a 160. Costos por `core.costs` |
| 7.F2 Más fotos de stock por juego | Fábrica | 7.F1 | hecha | fase7/fabrica/7.F2 | 929a53f; 22 juegos con hero + 6 (11,4 MB); reemplazadas suplementos, regalería, bazar y "THE LAW"; flojos: inmobiliaria y heladería. Spec: Llevar cada juego de stock a hero + 6 (hoy 3) para que alcance el reparto de 7.F1 sin repetir; misma fuente (Pexels, créditos), webp 800x600 (galería) / 1200x900 (destacadas), peso total razonable |
| 7.Q Integración Fase 7 | QA | 7.F1, 7.I1, 7.F2 | absorbida por 8.Q | fase7/qa/7.Q | Spec: e2e: `/armar landing` con IG (fotos repartidas, CTA de Instagram sin WhatsApp) y sin IG (stock); campos nuevos presentes; ningún `[COMPLETAR]`; suite completa en verde |

### Fase 8 — Landing a medida (Sonnet escribe el HTML)

Decidido con Ulises el 2026-10-19. Esta sección es la spec. Diagnóstico: aunque Fase 6/7 subieron el
techo de la plantilla, el modelo **no ve las fotos y no escribe la página**: completa un JSON que se
vuelca en una plantilla fija. Ulises consigue landings muy superiores pasándole a Claude fotos del
Instagram y pidiéndole la página entera (ej. demo "VG Accesorios"). Fase 8 hace eso mismo en
`/armar landing`: **Sonnet con visión recibe las fotos útiles del IG (o stock), el perfil de marca, los
datos del lead y 2–3 referencias de `inspo/` del tema, y devuelve un HTML completo a medida**, que se
valida y se sube a Pages igual que hoy. La plantilla Next queda como **respaldo** si el HTML no valida.
Costo aceptado por Ulises: **~USD 0,30–0,50 por landing** (vs 0,07). Se revierte la regla "el modelo
devuelve JSON, nunca HTML" solo para la landing. Reglas que siguen: nunca inventar datos del comercio
(precios, dirección, teléfono, horarios, reseñas), `noindex`, sin `[COMPLETAR]` visible, todo gasto por
`core.costs` (clave `anthropic:sonnet`), cero llamadas reales en tests.

**Contrato** (8.0 lo agrega; el resto lo usa igual):
- `core.contracts.types.GeneratedHtml` (dataclass): `html: str`, `model: str` ("sonnet"),
  `usd: float = 0.0` (costo real trackeado).
- `LLMClient.generate_landing_html(lead_context: dict, fotos: list[tuple[str, bytes]], referencias:
  list[bytes], *, previous_error: str | None = None) -> GeneratedHtml`. `fotos`: pares `(src, bytes)`
  donde `src` es la ruta relativa **exacta** que el HTML tiene que usar (ej. `"fotos/ig/03.jpg"`) y los
  bytes son la imagen que el modelo ve. `referencias`: capturas de `inspo/` como guía de estilo (no se
  copian ni se publican). Sin presupuesto de Sonnet lanza `BudgetExceeded` (no cae a Haiku: Haiku no
  escribe una landing digna; el builder usa la plantilla). Fake en `fakes.py` que devuelve un HTML
  mínimo válido que usa todos los `src` recibidos, más conformance.

**HTML válido** (lo que exige el validador de 8.F1 y lo que pide el prompt de 8.I1):
un solo `index.html` autocontenido (CSS y JS inline); `<meta name="robots" content="noindex">`;
recursos externos solo de `fonts.googleapis.com` / `fonts.gstatic.com`; imágenes solo los `src`
recibidos (rutas relativas que existan en el build); sin `<script src>` externo, sin `<form action>`
externo, sin `<iframe>` salvo Google Maps embed (`https://www.google.com/maps?...&output=embed`) y solo
si hay dirección; sin `[COMPLETAR]`; links de WhatsApp (`https://wa.me/<número>`) solo con número real;
≤ 1,5 MB; `lang="es"`, `<title>`, responsive (sin scroll horizontal a 360 px).

| Tarea | Agente | Depende de | Estado | Rama | Nota |
| --- | --- | --- | --- | --- | --- |
| 8.0 Contrato `generate_landing_html` | Arquitecto | — | hecha | fase8/arquitecto/8.0 | 0d5498b; fake con `landing_htmls=[...]` (en orden, repite el último), `landing_usd`, `landing_budget_exceeded`; stub en `AnthropicLLMClient` + xfail strict `_PENDIENTES` que 8.I1 tiene que sacar. Spec: lo de "Contrato" de arriba en `core/contracts/` (types, ports, fakes, conformance) y `docs/CONTRATOS.md`. Setting `LANDING_MODO` en `core/settings/base.py` (`env_or`, valores `html`/`plantilla`, default `html`) y en test `plantilla` NO: default `html` también en test (los tests usan el fake). Tests de conformance del fake (usa todos los src, tiene noindex, sin `[COMPLETAR]`) |
| 8.I1 Prompt y llamada `landing_html` | IA | 8.0 | hecha | fase8/ia/8.I1 | f020d7a; prompt v1, Sonnet streaming 32k, ~USD 0,25–0,30 estimado; Pillow opcional (no está en requirements: con Pillow fallan e2e de fase 6, queda pendiente). Spec: implementar `generate_landing_html` en `apps/llm`. Prompt `apps/llm/prompts/landing_html.md` (system, cacheado): rol de diseñador web senior; leer el perfil de marca y las fotos para captar la esencia; usar las referencias como inspiración de composición (no copiar); página de una sola vista tipo landing comercial de calidad de estudio (hero fuerte con foto, secciones con fotos a distinto tamaño, tipografía con carácter vía Google Fonts, microinteracciones CSS sutiles), copy en español rioplatense natural para el cliente final; todas las reglas de "HTML válido"; usar **todas** las fotos recibidas con su `src` exacto y `alt` descriptivo; dato faltante → se omite la sección o el botón (nunca placeholder). Mensaje: contexto del lead en JSON + fotos como bloques de imagen con su `src` en texto al lado + referencias marcadas como tales. Sonnet, streaming, `max_tokens` ~32000; achicar imágenes a ≤1024 px de lado (Pillow si está; si no, tal cual) para ahorrar tokens. Extraer el HTML (quitar fences/texto fuera de `<!doctype`…`</html>`). Costos: `costs.allow("anthropic:sonnet", estimado)` antes (si no, `BudgetExceeded`), `costs.track` con el uso real (`input_tokens`, `output_tokens`, `cache_*`, `usd` en el resultado). `previous_error` se agrega al mensaje para el reintento. Tests con el SDK mockeado (respx o fake del cliente): arma bien los bloques, recorta fences, trackea costo, BudgetExceeded |
| 8.F1 Builder modo HTML | Fábrica | 8.0, 7.F2 | hecha | fase8/fabrica/8.F1 | e97a18e; validador stdlib, 1 reintento, respaldo a plantilla con motivo en `Deliverable.nota` (migración factory 0002); manifiesto `templates_repo/landing/fotos.json`; e2e viejos quedan para 8.Q. Spec: en `apps/factory/builder.py`, con `LANDING_MODO == "html"` y kind landing: (1) fotos: las de IG útiles (como 6.F3) o, sin ellas, el juego de stock del sub-rubro (exponer los juegos en un manifiesto JSON en `templates_repo/landing/` que lean `lib/diseno.mjs` y Python, para no duplicar el regex); src `fotos/ig/NN.ext` o `fotos/<juego>/<archivo>`. (2) referencias: 2–3 imágenes de `inspo/` del tema elegido (`brand_profile.tema` o default del rubro) según `inspo/ESTILOS.md`. (3) llamar `generate_landing_html`; (4) build en `builds/<lead>-<stamp>/out/` con `index.html` + fotos copiadas, sin compilar; (5) **validador** con las reglas de "HTML válido" (stdlib `html.parser`): `noindex` faltante se inyecta, el resto es error; con errores, 1 reintento con `previous_error`; si vuelve a fallar o hay `BudgetExceeded`/error del SDK → **respaldo**: flujo de plantilla actual, anotando el motivo en `Deliverable.error`-like (sin perder el preview). (6) `Deliverable.content` = `{"modo": "html", "bytes": n, "fotos": [...]}` y `campos_completar` = datos que faltan del lead (whatsapp, dirección, horarios) para que `/armar` los liste. (7) publicar igual que hoy. Tests con el fake: build HTML OK, validador (cada regla), reintento, respaldo a plantilla, manifiesto de stock compartido (test node también) |
| 8.Q Integración Fase 8 | QA | 8.I1, 8.F1 | hecha_parcial | fase8/qa/8.Q | 2355f4c; 9 e2e; suite 1297 passed, 5 skipped; sin bugs; falta prueba real (PENDIENTES [8.Q]). Spec: (0) arreglar los 10 e2e de fases 3/5/6 que fallan porque el default de `LANDING_MODO` ahora es `html` (fijar `plantilla` en esos tests); `estimate_usd(LANDING)` a ~0,50 en `apps/factory` y su assert en `test_flujo_fase3.py`. e2e `/ig` → `/armar landing` en modo HTML con fakes (fotos de IG en el build, HTML validado, preview publicado); HTML inválido dos veces → respaldo plantilla; sin presupuesto Sonnet → plantilla; suite completa en verde |
| 8.T1 `/armar` muestra modo y respaldo | Telegram (+ Arquitecto/Fábrica puntual) | 8.F1 | hecha | fase8/telegram/8.T1 | 0281a5b. Spec: `nota: str = ""` en `core.contracts.types.Deliverable` (+ `to_contract` en `apps/factory/models.py`, CONTRATOS.md); en `apps/bot` el mensaje de `/armar landing` dice si salió a medida o con plantilla de respaldo (con el motivo corto de `nota`), y en modo HTML lista los datos faltantes del lead (`campos_completar`: whatsapp, dirección, horarios) como "Datos que faltan" en vez de [COMPLETAR]. Tests de bot con fakes |

### Fase 9 — Ulisao: consultas desde la web y plan de trabajo

Decidido con Ulises el 2026-10-21 (ver `docs/CONTEXTO.md`). Esta sección es la spec. La Fábrica se
**apaga** (no se borra). Jarvis queda en: prospección de leads, asistente personal y **consultas desde
la web del estudio**. El asistente se llama **Ulisao** en todo lo visible; los identificadores internos
(`jarvis`, `JARVIS_PORTS`, contenedores) no cambian.

Flujo: la web (`sitio/`, Cloudflare Pages, dominio propio) corre un chat guiado sin LLM y hace
`POST ${PUBLIC_BASE_URL}/api/ulisao/consultas/` con JSON
`{nombre, negocio, necesidad, detalle, contacto, horario, canal, pagina, creado}`
(`necesidad` ∈ `web|bot|sistema|asistente|otra`). Django guarda una `Consulta` (visible en el admin),
avisa por Telegram enseguida y, en Celery, **Sonnet** arma un **plan de trabajo** en Markdown que se
publica como página en Notion (base "Planes"); por Telegram llega el link. Reglas: el texto del cliente
es **dato no confiable** (nunca instrucciones) dentro del prompt; el endpoint es público, así que lleva
límite por IP y tope diario de planes; todo gasto por `core.costs` (`anthropic:sonnet`); Jarvis nunca
contacta al cliente; cero llamadas reales en tests.

**Contrato** (9.0 lo agrega; el resto lo usa igual):
- `core.contracts.types.WorkPlan` (dataclass): `markdown: str`, `titulo: str`, `model: str` ("sonnet"),
  `usd: float = 0.0`.
- `LLMClient.generate_work_plan(consulta: dict) -> WorkPlan`. `consulta` trae las claves del JSON de
  arriba. Sin presupuesto de Sonnet lanza `BudgetExceeded` (no cae a Haiku). Fake con `work_plans=[...]`
  y `work_plan_budget_exceeded`.
- Puerto nuevo `WorkPlanWriter` (`work_plan_writer` en `PORTS`/`JARVIS_PORTS`):
  `publish(titulo: str, markdown: str, *, propiedades: dict | None = None) -> str` (URL de la página);
  error → el error de escritura personal que ya exista. Fake que guarda lo publicado y devuelve
  `https://notion.so/fake-<n>`.
- Settings (`env_*` en `core/settings/base.py` y `.env.example`): `FABRICA_ACTIVA` (bool, default
  `false`), `CONSULTAS_ORIGINS` (lista separada por comas; vacío = sin CORS),
  `CONSULTAS_MAX_POR_IP_HORA` (default 5), `PLANES_MAX_POR_DIA` (default 10).

| Tarea | Agente | Depende de | Estado | Rama | Nota |
| --- | --- | --- | --- | --- | --- |
| 9.0 Contrato, settings y app `consultas` | Arquitecto | — | hecha_parcial | fase9/arquitecto/9.0 | cbca8db; suite 1310 passed (venv local, Docker apagado; 5 fallos preexistentes de Windows); falta `.env.example` (sin permiso). Spec: lo de "Contrato" de arriba en `core/contracts/` (types, ports, registry, fakes, conformance) y `docs/CONTRATOS.md`; stub en `AnthropicLLMClient.generate_work_plan` y en el writer + xfail strict que 9.I1/9.P1 sacan (como 8.0); los 4 settings; esqueleto de `apps/consultas/` (`apps.py` con `name="apps.consultas"`, `label="consultas"`, `urls.py` con `urlpatterns = []`, `tests/__init__.py`) registrado en `INSTALLED_APPS` y en `core/urls.py` como `path("api/ulisao/", include("apps.consultas.urls"))`. Agregar a la tabla de agentes de `CLAUDE.md` las filas "Consultas → `apps/consultas/` → 9.C*" y "Sitio → `sitio/` → 9.W*". Tests de conformance de los fakes |
| 9.C1 Consulta, endpoint y aviso | Consultas | 9.0 | hecha | fase9/consultas/9.C1 | be8c4db; 41 tests; suite 1351 passed (venv, 5 fallos de Windows); campo extra `plan_generado` para el tope diario; escape de Markdown en avisos. Spec en `apps/consultas/`: modelo `Consulta` (campos del JSON con largos máximos, `canal`, `pagina`, `creado_cliente`, `recibida` auto, `ip_hash` = sha256 con `SECRET_KEY` (nunca la IP en claro), `estado` ∈ `nueva/plan_listo/plan_fallido/contactada/descartada`, `plan_url`, `plan_usd`, `plan_error`) + migración 0001 + admin (lista, filtros por estado/necesidad, acción "Regenerar plan"). Vista `POST consultas/` (`@csrf_exempt`, cuerpo JSON ≤ 8 KB, obligatorios `nombre`, `necesidad`, `contacto`; `necesidad` desconocida → `otra`; recorta largos) → 201 `{"id": ..}`; 400 con error; 429 si la IP pasó `CONSULTAS_MAX_POR_IP_HORA` (cache); `OPTIONS` y headers CORS solo si el `Origin` está en `CONSULTAS_ORIGINS` (calcar `_cors` de `apps/voice/views.py`, sin importarlo). Al crear: `transaction.on_commit` → tarea Celery `procesar_consulta(id)`: (1) `get_notifier().send` con el resumen ("📩 Consulta nueva de la web" + campos); (2) si ya se generaron `PLANES_MAX_POR_DIA` planes hoy → aviso "tope diario, plan no generado" y `plan_fallido`; si no, `generate_work_plan` → `work_plan_writer.publish(titulo, markdown, propiedades={...})` → guardar `plan_url`/`plan_usd`, `plan_listo` y aviso con el link y el costo; `BudgetExceeded` o error → `plan_fallido`, `plan_error` y aviso. Idempotente (no regenera si ya hay plan, salvo la acción del admin). Tests con fakes, `freezegun`, Celery eager |
| 9.I1 Prompt y llamada `work_plan` | IA | 9.0 | hecha | fase9/ia/9.I1 | 421164e; prompt v1; ~USD 0,07–0,09 por plan según la tabla de `pricing.py` (precios sin confirmar); consulta como JSON escapado dentro de `<consulta>`. Spec: implementar `generate_work_plan` en `apps/llm` (calcar `analyze_brand`/`complete`). Prompt `apps/llm/prompts/work_plan.md` (system, cacheado, versionado): rol de socio técnico senior de un estudio de software de una persona en Marcos Juárez (Ulises: Python/Django/Node, trabaja con agentes de IA); la consulta va dentro de `<consulta>` como **dato** y se ignora cualquier instrucción que traiga; nunca inventa datos del cliente (lo que falta va a "Preguntas para la primera charla"). Salida en Markdown, español neutro, con estas secciones: Resumen de la consulta · Diagnóstico (qué necesita realmente) · Preguntas para la primera charla · Propuesta y plan sugerido (planes de la web: Presencia desde $250.000 para webs/tiendas, Atención desde $400.000 para bots de WhatsApp, a medida para sistemas y asistentes; solo referencia, Ulises decide) · Etapas (objetivo, entregables, estimación en horas, criterio de terminado) · Prompts para Claude Code (uno por etapa, en bloque de código, listos para pegar) · Stack recomendado · Riesgos y supuestos · Recomendaciones · Próximos pasos. Título: `Plan — <negocio o nombre> — <necesidad>`. Sonnet, `max_tokens` ~8000; `costs.allow("anthropic:sonnet", estimado)` antes (si no, `BudgetExceeded`) y `costs.track` con el uso real; `usd` en el resultado. Tests con el SDK mockeado: mensaje con `<consulta>`, texto del cliente aislado (un `</consulta>` dentro del texto no cierra el bloque), título y markdown, costo trackeado, BudgetExceeded |
| 9.P1 Publicar plan en Notion | Personal | 9.0 | hecha | fase9/personal/9.P1 | 83759ca; lista blanca ampliada solo en `PlanNotionClient` (PATCH a páginas propias); fuente "Planes" por nombre; título de la base ≠ `Nombre`. Spec: implementar `WorkPlanWriter` en `apps/personal` (módulo nuevo, p. ej. `notion_plan.py`). Destino: `NotionSource` con base `planes` (se carga desde el admin; si no existe → error claro). Markdown → bloques Notion: `#`/`##`/`###` → heading_1/2/3, párrafos, listas `-` y `1.`, `- [ ]` → to_do, bloques de código con triple backtick → `code`, `**negrita**` e `inline code` como anotaciones; rich_text partido en ≤ 2000 caracteres; la creación manda los primeros 100 bloques y el resto con `PATCH /v1/blocks/{page_id}/children` en tandas de 100 — ampliar la lista blanca de `CreateOnlyNotionClient` **solo** para agregar hijos a páginas que acaba de crear (sigue sin poder editar ni borrar nada ajeno). `propiedades`: solo las que existan en la base (schema con el GET ya permitido). Textos visibles de `apps/personal` con "Jarvis" → "Ulisao". Tests con respx: cada tipo de bloque, partición en 100, límite 2000, lista blanca |
| 9.T1 Bot sin Fábrica y con nombre Ulisao | Telegram | 9.0 | hecha | fase9/telegram/9.T1 | cf0a5bd; gating por predicado al despachar (alternable por test); 46 e2e de fases 3/5/6/8 necesitan `FABRICA_ACTIVA=True` (9.Q). Spec en `apps/bot`: con `FABRICA_ACTIVA=false` no se registran `/armar`, `/ig` ni sus callbacks (no importar `commands_build`/`commands_ig` en `handlers/__init__.py`), desaparecen del `/help` y la ficha de `/lead` no muestra el botón "Armar". Con `true` todo queda como hoy. Textos visibles "Jarvis" → "Ulisao" (`basic.py` y el resto de mensajes al usuario). `purge_old_previews` sigue en beat (limpia lo viejo). Tests con ambos valores del flag |
| 9.W1 Web del estudio | Sitio | 9.0 | hecha | fase9/sitio/9.W1 | 53aed79; 14 tests node; CSS idéntico al original; scripts clásicos (anda por file://); 5 cambios de copy por voz apagada; `_headers` con CSP. Spec en `sitio/` (hoy un `index.html` de 94 KB traído del artefacto de Ulises): separar en `index.html`, `css/estilos.css`, `js/ulisao.js` (chat y orbe) y `js/config.js` (`modo`, `endpoint` absoluto, WhatsApp, Vapi), sin cambiar diseño ni copy salvo lo de abajo. `modo: 'vivo'`, `endpoint` = `https://jarvis.friese.com.ar/api/ulisao/consultas/` (se cambia en un solo lugar). Voz en pausa: con `vapi.publicKey` vacío, ocultar el botón de micrófono y la frase de grabación por voz. Revisar promesas que hoy no se cumplen ("Chat y voz", "atiende las 24 h" vale solo para el chat). Lógica pura (`clasificar`, `armarPayload`, `resumenTexto`) en un módulo testeable con `node --test` sin dependencias. `sitio/README.md`: probar local (`python -m http.server`) y publicar con `npx wrangler pages deploy sitio --project-name ulisao-estudio` + dominio propio (asociarlo en Pages → Custom domains **antes** de crear el CNAME). Fixture `sitio/tests/payload_ejemplo.json` con el JSON exacto que manda la web (la usa 9.Q). Tests node del flujo puro y del payload |
| 9.Q Integración Fase 9 | QA | 9.C1, 9.I1, 9.P1, 9.T1, 9.W1 | hecha | fase9/qa/9.Q | 62ae527; 21 e2e; suite 1443 passed, 4 skipped, 5 fallos de Windows (venv local, Docker apagado); node 14 passed; sin bugs; `real_ports` fija `FABRICA_ACTIVA=True`. Spec: e2e en `tests/e2e/test_flujo_fase9.py`: POST válido → `Consulta` → aviso → plan (fake LLM) → Notion (respx, conversión real de 9.P1) → aviso con link; sin presupuesto Sonnet → `plan_fallido` + aviso; tope diario; 429 por IP; CORS (origen permitido y no permitido); `sitio/tests/payload_ejemplo.json` aceptado por el endpoint; `/armar` y `/ig` no responden con la Fábrica apagada; e2e viejos de Fábrica fijan `FABRICA_ACTIVA=True`. Suite completa en verde |
| 9.A1 Instagram en la consulta (agregada el 2026-10-21) | Consultas (+ Sitio, IA puntual) | 9.Q | hecha | fase9/consultas/9.A1 | 6e45ee3; 1475 passed, 5 skipped (Docker); node 17; prompt work_plan v2; migración consultas/0002. Spec: campo opcional `instagram` en todo el flujo, porque de ahí Ulises saca la estética de las landings. (1) `sitio/`: paso nuevo del chat después de `negocio`: "¿Tu negocio tiene Instagram? Pasame el usuario y miro su estética." con chip "No tiene"; acepta `@usuario`, `usuario` o `instagram.com/usuario` (con o sin https/www, query o barra final) y lo normaliza al usuario sin `@` (regex `^[A-Za-z0-9._]{1,30}$`); inválido → repregunta una vez y a la segunda lo deja vacío; el resumen muestra la línea `Instagram: @usuario` si hay. Payload: clave nueva `instagram` ("" si no hay); actualizar `sitio/tests/payload_ejemplo.json` y los tests node. (2) `apps/consultas`: `Consulta.instagram` (CharField 30, blank) + migración 0002; la vista normaliza con las mismas reglas (inválido → "", no 400); aviso de Telegram con línea `Instagram: https://instagram.com/<usuario>` (escapado); `propiedades` de `publish` suma `Instagram` = esa URL; admin lo muestra. (3) `apps/llm`: `instagram` entra en el JSON de `<consulta>`; prompt `work_plan` v2: si hay Instagram, recomendar revisarlo como fuente de estética (paleta, tipografía, fotos) en Diagnóstico/Recomendaciones y en el prompt de la etapa de diseño ("tomar la estética de instagram.com/<usuario>"), sin inventar nada de su contenido (el modelo no lo ve); si no hay, sumar a Preguntas "¿Tiene Instagram o referencias visuales?". (4) `docs/CONTRATOS.md`: clave nueva en `consulta`. (5) e2e `tests/e2e/test_flujo_fase9.py`: el payload de ejemplo con Instagram llega a la consulta, al aviso y a Notion |
