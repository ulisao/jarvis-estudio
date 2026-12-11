# Contexto del proyecto (leer primero)

Resumen para retomar Jarvis en una máquina nueva o en una sesión de Claude sin
historial. Las conversaciones anteriores **no** se conservan: todo lo que importa
está acá o en los archivos que se enlazan. Última actualización: 2026-12-06.

## Qué es y en qué estado está

Jarvis es una herramienta interna de un solo usuario (Ulises): prospecta comercios
de la zona (Google Places + puntuación con Haiku), manda un brief diario por
Telegram, arma borradores de servicios (landing, bot de WhatsApp, recepcionista) y
funciona como asistente personal (Notion + Google Calendar + lenguaje natural por
texto).

- **Todo el código de las Fases 0 a 4 está hecho y mergeado en `integracion`.**
  Suite completa: **924 tests en verde** (commit `00c0d07`).
- Lo que falta es **parte humana**: cargar claves, crear cuentas, OAuth y pruebas
  reales. Está todo en [`PENDIENTES_ULISES.md`](../PENDIENTES_ULISES.md) y, paso a
  paso, en [`docs/guia/01-puesta-en-marcha.md`](guia/01-puesta-en-marcha.md).
- Nunca se corrió con claves reales: los costos reales están **sin medir**.
- **2026-10-14: primera prueba real del bot, OK.** En la PC de desarrollo (Windows +
  Docker Desktop/WSL2) corren todos los contenedores más el túnel; Telegram contesta
  `/start`, `/help` y `/gasto` vía `https://jarvis.friese.com.ar`. Cargados en `.env`
  local: Anthropic, Telegram (token ya rotado una vez), túnel y `PUBLIC_BASE_URL`.
  El `.env` no está en git: al pasar al VPS hay que copiarlo a mano.
- **2026-10-15: Anthropic y Notion andando en local.** Lenguaje natural por Telegram
  clasifica y crea recordatorios en Notion. Google Places/Calendar **bloqueados**: el
  antifraude de Google Payments rechazó el alta de facturación (`OR_BACR2_59`, ver
  `PENDIENTES_ULISES.md` [1.D2]).
- Notion: la página se llama **"🧠 Jarvis"** (no "Mi Vida - Jarvis"). Fuentes cargadas en
  el admin con sus columnas reales: Compromisos y agenda (`Evento`/`Fecha`, sin estado),
  Académico (`Materia`/`Fecha limite`/`Estado`), Trabajo (`Tarea`/`Fecha`/`Estado`), Ideas
  (`Idea`, solo escritura) y Rutina y hábitos (inactiva: no tiene columna de fecha). Las
  fuentes viven en la base de datos, no en git: en el VPS hay que cargarlas de nuevo.
- **2026-10-15: Cloudflare Pages andando.** `/armar landing` con un lead manual de
  prueba subió bien (Direct Upload real OK, `noindex` OK). El link por deploy
  (`<hash>.<proyecto>.pages.dev`) da error SSL los primeros minutos de un proyecto
  nuevo; el del proyecto anda enseguida. La landing sale **muy básica**: rediseño
  anotado en `docs/IDEAS.md` como prioridad antes de usarla con clientes. El lead de
  prueba se borró; el proyecto `jv-panaderia-de-prueba-jarvis-1-1` queda en Pages
  hasta el borrado automático (60 días).
- **2026-10-15: Fase 5 completa** (`docs/COLA.md` → Fase 5, `PROGRESS.md`): `/ig <lead>
  @usuario` trae el Instagram con Apify, Haiku arma un perfil de marca y `/armar landing`
  lo usa; landing rediseñada como sistema componible con fotos de stock por rubro.
  Suite: 1104 passed. Falta la parte humana: token de Apify y aprobar fotos.
- **2026-10-17: Apify andando.** `/ig` + `/armar landing` probados con un lead manual
  (Cafe Racer, cargado desde el admin). La landing sigue muy básica: fotos de stock
  equivocadas (panadería para un café), `[COMPLETAR]` visibles, layout de plantilla.
- **2026-10-18: rubros nuevos y referencias listas.** Prospección apunta a gastronomía,
  ropa, cosméticos, gimnasio, abogados, inmobiliaria, arquitectura, bazar, suplementos,
  regalería y mueblería (migración `leads/0005`, 66 búsquedas activas). `inspo/` tiene 54
  referencias filtradas por Ulises, agrupadas en 6 estilos en `inspo/ESTILOS.md`. Los estilos se
  programaron en la Fase 6 (abajo).
- **2026-10-18: Fase 6 completa** (`docs/COLA.md` → Fase 6, `PROGRESS.md`): 6 temas de landing,
  fotos de stock por sub-rubro, fotos del Instagram del comercio en hero y galería, sin
  `[COMPLETAR]` visibles. Suite: 1188 passed. Falta probarla con un lead real
  (`PENDIENTES_ULISES.md` [6.Q]) y que Ulises revise las fotos de stock nuevas.
- **2026-10-19: Fases 7 y 8 completas.** Ulises probó Cafe Racer y la landing seguía lejos de
  lo que logra pasándole fotos del IG a Claude a mano. Fase 7 dio composición propia a cada tema
  y juegos de stock de hero + 6; Fase 8 cambia el enfoque: **Sonnet con visión escribe el HTML
  entero** a partir de las fotos útiles, el perfil de marca y 2–3 referencias de `inspo/`, con
  validador, un reintento y la plantilla como respaldo. Suite: 1297 passed, 5 skipped. Falta la
  prueba real (`PENDIENTES_ULISES.md` [8.Q]).
- **2026-10-21: cambio de rumbo (Fase 9).** La Fábrica se **apaga**: Ulises hace las páginas a
  mano porque nada de lo generado lo convenció. Jarvis queda en tres cosas: **prospección de
  leads**, **asistente personal** (Notion/Calendar) y **consultas desde la web del estudio**
  (`sitio/`, publicada en Cloudflare Pages con dominio propio): el chat guiado de la web manda la
  consulta a Django, llega aviso por Telegram y **Sonnet arma un plan de trabajo** (etapas, prompts
  para Claude Code, recomendaciones) en una página de Notion que Ulises ajusta. El asistente
  pasa a llamarse **Ulisao** (solo en lo visible; nombres internos `jarvis` quedan). Plan y tareas
  en `docs/COLA.md` → Fase 9.
  **Fase 9 completa el mismo día:** suite 1443 passed, 4 skipped (venv local; falta correrla en Docker).
- **2026-10-28: blindaje de seguridad y confiabilidad** (rama `seguridad/blindaje`, sin mergear): 19 hallazgos de 4 auditorías de seguridad + 10 de confiabilidad (topes de planes y de Apify, endpoint de consultas, webhook de Telegram por header, admin solo en `ADMIN_HOSTS`, contenedores sin root y con redes separadas, Redis con contraseña, SSRF del chequeo de webs, reintentos y avisos de tareas). **Antes de deployar** hay pasos en `.env` del servidor: `PENDIENTES_ULISES.md` → "Seguridad (blindaje 2026-10-28)". Decisiones en `docs/decisiones.md` (`[seguridad]`, `[confiabilidad Rn]`).
- **2026-10-29: leads, 70 por semana + Instagram automático** (rama `leads/instagram-auto`, encima de
  `seguridad/blindaje`, sin mergear): Ulises contacta ~10 por día y tenía 185 sin revisar, así que la prospección
  de Apify baja a ~70 lugares por semana (14 búsquedas que rotan entre las 66 activas, ~USD 0,36). Después del
  resumen de siempre, Jarvis busca el Instagram de cada lead de la corrida (lo que enlaza su web, o Google vía
  Apify), lo valida contra el lead (nombre, pueblo, teléfono, web, rubro) y lo deja `confirmado`, `dudoso` o
  `no_encontrado`; baja la foto de perfil, la bio y las 6 fotos más nuevas, y manda un segundo resumen. La ficha
  del lead en el panel muestra todo; `/ig <lead>` lo busca a mano y `/ig <lead> @usuario` lo corrige (ya no
  depende de la Fábrica). Apify esperado ~USD 3,5/mes (tope 5). Pasos: `PENDIENTES_ULISES.md` → "Leads: 70 por
  semana + Instagram automático".
- **2026-10-29: agente de marketing charlado y aprobado para construir** (sin plan todavía): reels y carruseles generados desde las ideas del panel (Remotion + guion JSON con Sonnet, estética del canvas de historias), aprobados en el panel y subidos a mano por Ulises. Todo en `docs/IDEAS.md` → "Agente de marketing". Costo estimado ~USD 1–4/mes; ojo con el techo general de USD 10 (suma Apify). Plata real hoy: solo Anthropic (~USD 1,5–5/mes; con marketing ~3–9); Oracle, Cloudflare y Apify (dentro de sus USD 5 gratis) no cobran.
- **2026-11-06: agente de marketing completo en la rama `fase12/marketing/completar`** (sin mergear a `integracion`). Hecho: render Remotion (reel, carrusel e historia con `stickers.txt`), guion con Sonnet, pipeline Generar/Rehacer/Aprobar/Rechazar en el panel, subida de grabación, métricas cargadas a mano, catálogo de las 48 piezas de los dos zips (`cargar_catalogo`), estrategia 70/30 sin repetir y tanda semanal de ideas (lunes 08:00, Haiku). Suite completa en verde, e2e en `tests/e2e/test_flujo_fase12.py`. Sigue (parte humana): probar el render en Oracle arm64 real, correr `python manage.py cargar_catalogo` en el VPS, levantar el servicio `render`, prender `MARKETING_ACTIVO` y cargar métricas a mano. Guía: `apps/marketing/README.md`.
- **2026-11-07: el agente de marketing ya no hace reels** (pedido de Ulises: los que tenía generados no le gustan, los hace a mano y no se toman en cuenta). Solo carrusel e historia: no se generan ni se proponen (contrato `validar_idea`, prompts, panel sin Generar), los reels existentes quedan fuera del contexto de no repetir, similitud, ranking, mix y temas, y el catálogo pasó de 48 a 36 piezas. La composición Remotion de reel se conserva.
- **2026-11-08: se eliminan la voz y la Fábrica** (rama `mejoras/panel-bot`, pedido de Ulises: "los pdfs dejalos, el resto borra todo"). Fuera: Vapi (`apps/voice`, `web_widget/`, `/voice/`, `/llamadas`, "Lo llamo después", avisos de voz, `CallLog`), voz local Whisper/Piper (`compose.voice.yml`, `voice_selftest`) y la Fábrica (`apps/factory`, `templates_repo/`, `inspo/`, `/armar`, `compose.builder.yml`, prompts y métodos de landing/contenido/marca del LLM, `ServiceBuilder`, settings `FABRICA_ACTIVA`/`LANDING_*`/`BUILDS_DIR`/`FACTORY_*`/`BUILDER_TOKEN`/`CLOUDFLARE_API_TOKEN`/`CLOUDFLARE_ACCOUNT_ID`). Quedan: `/ig` de leads, el túnel (`CLOUDFLARE_TUNNEL_TOKEN`), el audio del bot que responde "la voz está desactivada", `Lead.brand_profile` con datos viejos y las filas históricas `vapi` de `ApiCost` (etiqueta "Vapi (histórico)"). **Base de datos:** la migración `core/costs/0003_baja_voz_y_fabrica` borra con `DROP TABLE IF EXISTS` las tablas `voice_call`, `voice_vapiassistant` y `factory_deliverable` (más filas huérfanas de content types, permisos, log del admin y `django_migrations` de `voice`/`factory`); corre sola con el `migrate` del arranque de `web`, sirve en Postgres y SQLite, es idempotente y **no se puede revertir** (se pierden las llamadas y borradores viejos: hacer backup antes del deploy). Un solo deploy, no hace falta pasar por una migración intermedia de las apps. En el servidor, sacar del `.env` las variables `VAPI_*`, `VOICE_*`, `STT_URL`, `TTS_URL`, `WHISPER_*`, `PIPER_*`, `FACTORY_*`, `BUILDER_TOKEN`, `FABRICA_ACTIVA`, `LANDING_*`, `CLOUDFLARE_API_TOKEN` y `CLOUDFLARE_ACCOUNT_ID`, y borrar la carpeta `builds/` y los volúmenes `voice_models` y `factory_npm_cache` (`docker volume rm`). La guía `docs/guia/` marca como *(eliminado)* las secciones de esas piezas; `docs/fases/` y `docs/COLA.md` siguen como historia.
- **2026-12-05/06: todo en producción en Oracle** (leads con dossier y 3 demos por semana (las demos se sacaron el 2026-12-07), radar de
  competencia, métricas de Instagram por API, guiones de reels, piezas automáticas, carpeta de Drive
  por semana, edición de videos, plan semanal con días/horas/formato y tendencias). Panel reorganizado
  por áreas (Ventas, Marketing, Día a día, Plata) con bandeja única en el inicio (PRs 9 y 11).
- **2026-12-06: auditoría del sistema y su implementación en 9 PRs chicos (12 a 20)**, que Ulises mergea
  a medida que los lee. Meta de Ulises: *"una agencia totalmente automatizada: yo solo hablo con
  clientes, apruebo demos y apruebo y subo los posts, NADA MAS"*. Ulises **no usa Telegram**: todo se
  centra en el panel, que mira una vez por día. Nada se publica en Instagram sin su aprobación.
  - PR 12: tests en GitHub Actions en cada push y PR.
  - PR 13: pantalla **Sistema** (app `apps/sistema`): última corrida, duración y error de cada tarea Celery.
  - PR 14: **avisos en el panel** (`bot.Aviso` + `PanelNotifier` como notifier por defecto); Telegram
    queda opcional con `AVISOS_TELEGRAM=true`. Los botones de los avisos corren el mismo handler del bot.
  - PR 15: **bandeja de aprobación** en el inicio con botones (aprobar/rechazar piezas, demos,
    seguimientos con link de WhatsApp, guion grabado, tarea hecha, cobro cobrado).
  - PR 16: **publicar en Instagram lo aprobado** (`apps/marketing/publicar.py`): aprobar un render =
    programarlo a la hora del plan; beat cada 5 min; URLs públicas firmadas en `/ig/m/`;
    `IG_PUBLICAR_ACTIVO`. Falta permiso `instagram_content_publish` y la ruta `^/ig/.*` en el túnel.
  - PR 17: **resultado de visitas** (`apps/leads/resultados.py`) y ruta en Google Maps por localidad.
  - PR 18: **presupuesto borrador automático** cuando el plan de una consulta queda listo
    (`PRESUPUESTO_PRECIO_HORA_ARS`).
  - PR 19: **backup diario de la base a Drive** (`core/backup.py`, `BACKUP_DRIVE_ACTIVO`).
  - PR 20: limpieza (Hoy → inicio, sin pestaña Estrategia, sin catálogo viejo, sin aviso de ideas,
    `PERSONAL_BACKEND=db` por defecto).
  Pasos de servidor de cada uno: `PENDIENTES_ULISES.md` → "Auditoría 2026-12".
- **2026-12-07: fuera las demos automáticas.** Ulises: la IA casi nunca diseña bien en un solo
  intento, así que prefiere iterar a mano con Claude. Jarvis sigue armando el **dossier** (Haiku +
  búsqueda web, lunes 06:00) y la ficha del lead da un **brief para Claude** (`apps/leads/brief.py`:
  Copiar, .md y zip con las fotos de su Instagram). La bandeja muestra "Diseñar la demo de X" con
  "Ya la armé" / "No va" (`Lead.demo = {"estado": "hecha"|"no_va"}`). Fuera: landing con Sonnet,
  demo de bot, "Construir igual", prompts `demo_landing`/`demo_bot` y el handler `demo:` del bot.
  Las piezas de Instagram (Remotion) siguen; si no le convencen, pasan también a brief.
- **2026-12-11: el foco pasa de la demo a la primera charla.** Ulises: lo que más cuesta es captar la
  atención del dueño, no armar la demo, y no viene de ventas. El dossier (prompt `dossier_lead` v2) suma
  `abordaje`: quién decide, señales concretas con fuente, gancho, guion de 30 segundos, preguntas, qué
  no decir, cuándo ir, objeciones con respuesta y el paso chico a pedir al final. En la ficha es la
  tarjeta **"Cómo entrarle"**, con el botón "Preparar la visita" para cualquier lead (tarea
  `preparar_visita`, mismo tope `DEMOS_TOPE_MENSUAL_USD`). El brief para la demo queda para después.
- **Próxima sesión (histórico, 2026-10):** puesta en marcha de la Fase 9 (`PENDIENTES_ULISES.md` [9]: base "Planes",
  ruta del túnel, Pages con dominio propio, `CONSULTAS_ORIGINS`), primer plan real y ajuste del
  prompt `apps/llm/prompts/work_plan.md`. Cuando Ulises compre el dominio: cambiar el endpoint en
  `sitio/js/config.js` y `sitio/_headers`. Pendiente aparte: destrabar Google o contratar el VPS.

## Decisiones vigentes (tomadas en chats, no están en el spec original)

| Fecha | Decisión | Efecto |
| --- | --- | --- |
| 2026-09-30 | Voz local (Whisper/Piper) apagada por defecto | `stt`/`tts` en el profile `voice` del compose; 4.T2 es solo texto (un audio responde "la voz está desactivada") |
| 2026-10-01 | **Toda la voz en pausa** (Vapi + local) hasta que Jarvis se pague solo | Sin `VAPI_PUBLIC_KEY`, `/voice/status` da `enabled: false` y no gasta. Pasos de voz en "Para más adelante" de `PENDIENTES_ULISES.md` |
| 2026-10-01 | ~~Jarvis va a correr en la PC vieja de la abuela de Ulises (no VPS, no homelab)~~ **(reemplazada el 2026-10-14)** | Ver la fila del 2026-10-14 |
| 2026-10-14 | **Jarvis va a correr en un VPS pago** (servidor Linux alquilado), no en la PC de la abuela. Proveedor sin elegir; referencia (verificar antes de comprar): Hetzner Cloud CX23, 2 vCPU, 4 GB RAM, 40 GB NVMe, ~EUR 5,49/mes (~USD 6-7); alternativa Contabo Cloud VPS S (8 GB) ~USD 7/mes. DigitalOcean/Vultr de 4 GB (~USD 24/mes) quedan descartados por caros | Tamaño según `docs/guia/01-puesta-en-marcha.md` §1.1: 2 GB mínimo, 4 GB cómodo, 20 GB de disco. IP pública fija: la clave de Google Places se puede restringir a esa IP. La voz local sigue apagada (un VPS de 4 GB queda justo para Whisper/Piper) |
| 2026-10-01 | Presupuesto de APIs sin voz: **~USD 2/mes** (tope duro USD 10 en `core.costs`, que cubre **solo las APIs**) | Haiku por defecto; Sonnet solo en la Fábrica |
| 2026-10-14 | Presupuesto total: APIs ~USD 2 + VPS ~USD 6-7 = **~USD 8-9/mes** (peor caso con las APIs al tope: ~USD 16-17/mes) | El VPS es un costo fijo **fuera de `core.costs`**: el contador y el tope de USD 10 no lo ven |
| 2026-10-14 | El túnel usa `jarvis.friese.com.ar` (dominio de otro proyecto de Ulises) | Solo lo ven Telegram/Vapi, no la gente. Si se prende el widget de voz en la web del estudio, la URL aparece en el código fuente: ahí conviene un dominio propio (cambiar `PUBLIC_BASE_URL`, rutas del túnel, `set_telegram_webhook` y `sync_vapi_assistant --force`) |
| 2026-10-15 | La clave de Anthropic tiene que tener ámbito de **workspace** (Default) | Las de ámbito "Organización" (`sk-ant-usr-...`) dan 400 sin el header `anthropic-workspace-id`; como alternativa Jarvis acepta `ANTHROPIC_WORKSPACE_ID` en `.env` |
| 2026-10-14 | Logs de `httpx`/`httpcore` en `WARNING` | En `INFO` imprimían la URL de Telegram con el token del bot |
| 2026-10-15 | Presupuesto de APIs: el tope sigue en **USD 10**; se puede subir a **USD 20** solo si es muy necesario | No se cambia `core.costs` por adelantado; si una función lo exige, justificarlo y anotarlo acá |
| 2026-10-15 | Fase 5: estética del negocio desde su Instagram (`/ig` a mano + Apify + Haiku) y landing componible | Plan y tareas en `docs/COLA.md` → Fase 5 |
| 2026-10-17 | Landings: la Fase 5 quedó básica. Plan Fase 6: Ulises junta referencias en `inspo/<rubro>/` (5–8 por rubro), se diseñan a mano 5–6 **estilos de código** transversales a los rubros y el bot elige estilo según el Instagram (Haiku/Sonnet devuelve JSON, no HTML). Descartado que Sonnet genere el HTML completo (~USD 0,30–0,40 por landing, inconsistente) | `inspo/README.md`. Fotos del Instagram en hero/galería y no publicar con `[COMPLETAR]` visibles |
| 2026-10-18 | Rubros de prospección: se suman cosméticos, abogados, arquitectura, bazar, suplementos deportivos, regalería y mueblería; ferretería, estética, veterinaria y taller quedan desactivados | Migración `leads/0005`; se prenden o apagan desde el admin (`SearchTarget`). Las carpetas de `inspo/` siguen estos rubros |
| 2026-10-18 | Fase 6: 6 estilos transversales (oscuro, editorial, cálido, color, profesional, tipográfico) | `inspo/ESTILOS.md`; el rubro queda como estilo por defecto si el Instagram no da señales |
| 2026-10-19 | **Fase 8: la landing la escribe Sonnet (HTML completo a medida)**, reemplaza lo descartado el 2026-10-17. Costo aceptado ~USD 0,30–0,50 por landing (estimado del bot: 0,50); con el techo de Sonnet en USD 9 son ~20 por mes | `LANDING_MODO=html` (default) o `plantilla`; la plantilla Next queda de respaldo. El preview que manda el bot es la URL del proyecto de Pages (`<proyecto>.pages.dev`), no la del deploy |
| 2026-10-21 | **Fábrica apagada** (no borrada): `FABRICA_ACTIVA=false` saca `/armar` y `/ig` del bot. Reemplaza las decisiones de landings del 2026-10-17 y 2026-10-19 | El código de `apps/factory/` y `templates_repo/` queda; se puede volver a prender |
| 2026-10-21 | El asistente se llama **Ulisao** en todo lo visible (bot, web, Notion, docs) | Paquetes, contenedores, `JARVIS_PORTS` y el repo siguen como `jarvis` |
| 2026-10-21 | Web del estudio en el repo (`sitio/`), publicada en **Cloudflare Pages con dominio propio**. Su chat guiado (sin LLM, USD 0) hace `POST` a `${PUBLIC_BASE_URL}/api/ulisao/consultas/` (CORS solo para el dominio de la web) | La web sigue en línea aunque se caiga el servidor; si el POST falla, el chat ofrece WhatsApp |
| 2026-10-21 | Cada consulta de la web genera un **plan de trabajo con Sonnet** en una página de Notion (base "Planes"); por Telegram llega el aviso y el link. Sonnet (no Haiku) por pedido de Ulises: más completo | Usa el techo de Sonnet que liberó la Fábrica. El endpoint es público: límite por IP y tope diario de planes para que el spam no queme presupuesto |
| 2026-10-21 | Dominio de la web: **estudiobaretta.com.ar** (NIC Argentina), zona en Cloudflare (Free) y asociado al proyecto de Pages `ulisao-estudio` junto con `www`. El endpoint de consultas sigue en `jarvis.friese.com.ar` | Mover el endpoint a `api.estudiobaretta.com.ar` es opcional: exige ruta nueva en el túnel, `DJANGO_ALLOWED_HOSTS` y cambiar `sitio/js/config.js` y `sitio/_headers` |
| 2026-10-21 | **Servidor: Oracle Cloud Always Free** (Ampere A1 ARM, 2 OCPU / 12 GB, Ubuntu 24.04, región São Paulo), en vez de un VPS pago. Reemplaza la fila del 2026-10-14 | Costo del servidor USD 0; el presupuesto queda solo en las APIs. Cuenta en Pay As You Go para que Oracle no recupere la máquina por inactividad, con budget de USD 1 como alarma. Todas las imágenes de Docker del repo tienen versión arm64. Paso a paso: `docs/guia/05-oracle-cloud.md` |
| 2026-10-27 | **Panel Ulisao (Fase 11): lo del negocio sale de Notion** a modelos propios (`apps/estudio`) y a un panel en `/panel/` (Django templates + HTMX, estética de dashboard oscuro). Entran Trabajo, Compromisos, Ideas, Planes, Contactos, Finanzas, Proyectos personales y Contenido; Académico, Rutina, Fitness, Ocio y Lecturas siguen en Notion | `PERSONAL_BACKEND=db` en el `.env` lo activa; `importar_notion` trae lo de Notion sin duplicar. Notion queda de solo lectura dos semanas como respaldo. Pasos en `PENDIENTES_ULISES.md` [11] |
| 2026-10-29 | **Prospección de ~70 lugares por semana** (rotan las búsquedas) e **Instagram automático** de los leads de cada corrida, validado contra el lead; sin capturas de pantalla (se ve en el panel) | `PROSPECCION_LUGARES_SEMANALES`, `IG_AUTO_ACTIVO`, `IG_CANDIDATOS_MAX`; Apify esperado ~USD 3,5/mes dentro de su tope de 5. `/ig` pasa a ser de leads |
| 2026-10-29 | **Agente de marketing (Fase 12)**: reels y carruseles con Remotion desde un guion JSON de Sonnet, render en un contenedor aparte en Oracle, aprobados en el panel y subidos a mano. Tope propio `MARKETING_TOPE_MENSUAL_USD` (3), apagado con `MARKETING_ACTIVO=false` | Plan en `docs/COLA.md` → Fase 12. Primero el prototipo de componentes (12.M1) y Ulises aprueba la estética |
| 2026-10-29 | **El techo general de USD 10 de `core.costs` mide solo Anthropic**: los proveedores con tope propio (Apify, 5) dejan de sumar | Anthropic: planes ≤ 3 + marketing ≤ 3 + Haiku ~1–2. Peor caso de plata real USD 15 solo si Apify pasa a cobrar. Lo implementa 12.0 |
| 2026-11-08 | **Se eliminan la voz (Vapi + local) y la Fábrica** del código y la base. Reemplaza las filas de voz y Fábrica de arriba (2026-09-30, 2026-10-01, 2026-10-17 a 2026-10-21) | Ver la entrada del 2026-11-08 arriba. Migración `core/costs/0003_baja_voz_y_fabrica` (DROP TABLE IF EXISTS) |
| 2026-12-05 | **Dossier + demo automática de los 3 mejores leads por semana** (lunes 06:00). Haiku con búsqueda web arma el dossier (dolores con fuente, qué necesita, objeciones, frase de apertura); según la necesidad se arma una landing con Sonnet (método del skill diseno-wow y fotos de su Instagram) o una demo de bot de WhatsApp. **Si necesita e-commerce no se construye**: llega el aviso con el botón "Construir igual". El techo de Claude sube de **USD 10 a 15** (`MONTHLY_BUDGET_USD=15`, `BUDGET_HARD_STOP_USD=14`), con tope propio de demos `DEMOS_TOPE_MENSUAL_USD` (6) | `apps/leads/demos.py`, `apps/llm/dossier.py`; demo en `MEDIA_ROOT/demos/<id>/index.html`, adjunta en Telegram y en el panel (`/panel/leads/<id>/demo/`). Apagar con `DEMOS_ACTIVO=false` |
| 2026-11-09 | **Archivos adjuntos en el panel** (pieza, proyecto, consulta) en `MEDIA_ROOT/adjuntos`, servidos solo por vistas staff (sin MEDIA_URL público); caption editable con botón Copiar en la pieza; tope `ADJUNTOS_MAX_MB` (100) | App `apps/archivos`. Importar los paquetes de Instagram: `python manage.py importar_adjuntos <zip o carpeta>...` (idempotente; reels sin catálogo se crean; perfil y destacadas se suben a mano) |
| 2026-12-05 | **Radar de competencia + métricas automáticas de Instagram** (rama `marketing/radar-metricas`): domingo 21:10 Apify lee 8 cuentas de la competencia directa y Sonnet escribe un brief que alimenta las ideas del lunes; cada día 05:10 la API de Instagram trae alcance, guardados, compartidos y vistas del estudio y los copia a las piezas | `RADAR_ACTIVO`, `RADAR_TOPE_MENSUAL_USD` (1), `INSTAGRAM_ACCESS_TOKEN`. Costo extra ~USD 0,10 de Apify + ~0,40 de Sonnet por mes. Pasos en `apps/marketing/README.md` |
| 2026-12-06 | **Contenido completo del agente de marketing**: guiones de reels hablados (lunes), piezas renderizadas solas, edición de videos subidos a Drive (cortes, 9:16, subtítulos) y carpeta de Drive por semana | Ver `apps/marketing/README.md` §Contenido completo. Apagado hasta `DRIVE_ACTIVO=true` y `google_calendar_auth` con Drive |
| 2026-12-06 | **Equipo de marketing**: plan semanal con días, horas y formato por lugar; radar de virales y sonidos por hashtag | `apps/marketing/plan.py`, `calendario.py`, `tendencias.py`; README §Equipo de marketing |
| — | Ulises habla con los clientes en persona; Jarvis **nunca** contacta terceros | Restricción dura del prompt maestro |
| 2026-12-06 | **Todo centrado en el panel, Telegram opcional.** Ulises no mira Telegram: los avisos quedan en `/panel/avisos/` y los pendientes con botón en el inicio | `JARVIS_PORTS["notifier"] = PanelNotifier`; `AVISOS_TELEGRAM=true` vuelve a mandar copia por Telegram |
| 2026-12-06 | **Instagram se publica solo, pero solo lo aprobado** por Ulises en el panel, a la hora del plan o con "Publicar ahora". Si falla no reintenta solo | `apps/marketing/publicar.py`, `IG_PUBLICAR_ACTIVO` (false hasta tener el permiso de Meta) |
| 2026-12-06 | PRs chicos, uno por tema, que Ulises mergea a medida que los lee | Cada PR trae sus pasos de servidor en la descripción |
| 2026-12-11 | **Jarvis aprende de las correcciones de Ulises, pero no cambia nada sin que él confirme.** Descartar un lead pide motivo; si un rubro (o una localidad por "Muy lejos", o comercios chicos por "Muy chico") se descarta 3 veces y nunca funcionó, propone una regla en la bandeja: "No buscar más" (pausa búsquedas y descarta solos los nuevos), "Bajarles el puntaje" (−25 sobre el de la IA) o "Seguir igual". En el radar: "Dejar de mirar" una cuenta, "No es de mi rubro" en los virales, y si 3 cuentas ignoradas vienen del mismo hashtag propone dejar de buscarlo | `apps/leads/aprender.py`, `apps/marketing/aprender.py`; panel: Leads → "Lo que aprendió". Sin IA ni gasto extra (ahorra Apify y Haiku) |

El detalle técnico de cada decisión está en [`docs/decisiones.md`](decisiones.md)
(append-only, una línea por decisión con su id de tarea).

## Mapa de documentos

| Archivo | Para qué |
| --- | --- |
| `CLAUDE.md` | Reglas del repo, stack, carpetas por agente, cómo correr |
| `docs/CONTEXTO.md` | Este archivo: estado y decisiones de los chats |
| `docs/fases/` | Spec original por fase (solo lectura) |
| `docs/COLA.md` | Todas las tareas con estado y rama |
| `PROGRESS.md` | Qué hizo cada tarea, 3–5 líneas |
| `PENDIENTES_ULISES.md` | Lo que solo puede hacer Ulises |
| `docs/CONTRATOS.md` | Puertos (Protocols) entre apps |
| `docs/decisiones.md` | Decisiones técnicas por tarea |
| `docs/guia/` | Guía de usuario: puesta en marcha, arquitectura, uso, troubleshooting |
| `docs/IDEAS.md` | Ideas sin planificar (ampliar zona de prospección, prender la voz) |
| `odd/tasks/guia-usuario.md` | Seguimiento de cuando se escribió la guía |

## Cómo se trabajó (para seguir igual)

- La sesión principal de Claude actúa de **Despachante**: lee `docs/COLA.md`,
  marca tareas `en_curso`, lanza un subagente por tarea en un worktree aislado
  (rama `faseN/<agente>/<id>` desde `integracion`), revisa, mergea a `integracion`,
  corre la suite completa y actualiza `COLA.md`, `PROGRESS.md` y
  `PENDIENTES_ULISES.md`. Las reglas de los subagentes están en `CLAUDE.md`.
- Arreglos nuevos se agregan como filas en la tabla "Arreglos" de `docs/COLA.md`.
- Commits con el formato de `CLAUDE.md` (`[faseN][agente] <id>: ...` o
  `[despachante] ...`).
- `integracion` es la rama de trabajo y está pusheada a `origin`. `main` se puso al
  día con `integracion` el 2026-10-15 (fast-forward); mergear de nuevo cuando Ulises lo decida.
- Las carpetas `.claude/worktrees/` son locales y desechables; no hace falta
  migrarlas (todas las ramas útiles ya están mergeadas en `integracion`).

## Qué sigue

1. ~~Crear la máquina gratis de Oracle Cloud y mudar Jarvis~~ **Hecho el 2026-10-26**: Jarvis
   corre en Oracle (instancia `ulisao`, VM.Standard.A1.Flex, cuenta en Pay As You Go con
   budget de USD 1), base restaurada desde la PC, túnel y Telegram OK. La PC quedó apagada
   (`docker compose down`, sin `-v`) como respaldo. Claves del `.env` rotadas el mismo día
   (habían quedado expuestas en un chat). Backup diario por cron a las 04:00 en
   `~/backups` del servidor, con limpieza de los de más de 30 días; bajar copias a la PC cada
   tanto con `scp`.
   **2026-10-26: leads desde Apify (10.D1).** La facturación de Google sigue trabada
   (`OR_BACR2_59`), así que la prospección semanal usa el Google Maps Scraper de Apify
   (`LEADS_SOURCE=apify`, default): una corrida para todas las búsquedas, máx. 5 lugares por
   búsqueda (~1.000/mes, dentro de los USD 5 gratis de Apify), sin refresco de leads viejos.
   `LEADS_SOURCE=places` vuelve a Google Places si algún día se destraba.
   **2026-10-26: admin publicado** en `https://jarvis-admin.friese.com.ar/admin/`, detrás de
   Cloudflare Access (app `jarvis-admin`, política "Solo Ulises": solo su email) y con
   `ADMIN_VIA_TUNNEL=true` en el `.env` del servidor. `jarvis.friese.com.ar` sigue sin ruta a
   `/admin` (404).
2. Cargar claves en este orden: `.env` de prod → Anthropic → Telegram + túnel →
   Google Places → Notion → Google Calendar → Cloudflare Pages. (Anthropic, Telegram y
   túnel ya probados en local el 2026-10-14; lo próximo en local es Google Places.)
3. Pruebas reales: corrida mínima de 1.Q (medir costo), `/armar` real (3.T1),
   Lighthouse (3.F1), 8/10 de lenguaje natural (4.T2), checklist legal (4.Q).
4. Anotar resultados reales en `PROGRESS.md`.
5. Más adelante: ampliar zona de prospección (`docs/IDEAS.md`). La voz ya no existe (2026-11-08).
6. **Deploy de la rama `mejoras/panel-bot` (2026-11-08)** — adjuntos, publicación del día, Hoy/embudo,
   presupuestos/cobros/horas y agentes (seguimiento, revisión semanal, monitor de webs). Ver
   `odd/tasks/mejoras-panel-bot.md`. En el servidor: merge a `integracion`/`main`, `git pull`,
   `docker compose up -d --build` (dependencias nuevas: fpdf2 + Pillow), `docker compose run --rm web
   python manage.py migrate` (voz y fábrica borran tablas; estudio 0006 y 0007), backup antes.
   Variables nuevas opcionales en `.env`: `ESTUDIO_DATOS` (JSON con CUIT, email, teléfono del PDF),
   `SEGUIMIENTO_ACTIVO`, `SEGUIMIENTO_DIAS` (3), `SEGUIMIENTO_MAX_POR_CORRIDA` (5),
   `REVISION_SEMANAL_ACTIVA`, `MONITOR_WEBS_ACTIVO`, `MONITOR_WEBS_TIMEOUT_S` (10); sacar las de
   Vapi y fábrica. Después: `importar_adjuntos` con los zips de Descargas y cargar la web de
   cada cliente en su Contacto para el monitor.

## Migración a Windows (2026-10)

Ulises pasa de Fedora a Windows para desarrollar. Esto aplica **solo al desarrollo
local**: producción corre en el VPS, que clona desde git (el repo guarda LF, así que
el problema de CRLF solo afecta al Docker local de Windows). Para que todo siga andando:

- **Clonar dentro de WSL2** (Ubuntu), no en `C:\`: Docker Desktop con backend
  WSL2, y el repo en `~/jarvis-estudio` de WSL. Los bind mounts desde `C:\` son
  lentos y cambian permisos.
- Antes de clonar: `git config --global core.autocrlf input` (los archivos tienen
  que quedar con LF; CRLF rompe scripts y Dockerfiles dentro de los contenedores).
- `git clone https://github.com/ulisao/jarvis-estudio.git && git checkout integracion`
- El `.env` **no está en git**. En la máquina vieja no había uno cargado (todo
  corría con defaults); en la nueva: `cp .env.example .env`.
- Verificar: `docker compose build && docker compose run --rm --no-deps web pytest`
  → 924 passed.
- La memoria de Claude (Engram y `~/.claude`) **no se migra**: este archivo la
  reemplaza. Si se toma una decisión nueva en un chat, agregarla a la tabla de
  "Decisiones vigentes" de arriba y a `docs/decisiones.md`.
