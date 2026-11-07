# Contratos entre agentes (`core/contracts`)

Cada agente programa contra estos contratos y **nunca** importa la implementación de
otro agente. Lo que todavía no existe se usa desde los fakes. Cambios a este archivo o
a `core/contracts/` solo vía Despachante.

| Módulo | Qué tiene |
| --- | --- |
| `core.contracts.types` | dataclasses y enums (Python puro, sin Django) |
| `core.contracts.ports` | `typing.Protocol` de cada puerto + excepciones de contrato |
| `core.contracts.fakes` | un fake en memoria por puerto, con estado inspeccionable |
| `core.contracts.registry` | `get_<puerto>()`: la implementación activa (real o fake) |
| `core.contracts.conformance` | suite de chequeos reutilizable: la misma para fake y real |
| `core.notify` | reexporta `Notifier`, `Button`, `get_notifier` |

Todo se puede importar también desde `core.contracts` (`from core.contracts import Lead, LeadStatus`).

## Reglas generales

- **Tiempos:** todo `datetime` es *aware*. Los fakes lanzan `ValueError` con datetimes naive.
  Las franjas horarias se evalúan en `America/Argentina/Cordoba`.
- **Dinero:** `Decimal` (ej. `Call.costo_usd`, `ServiceBuilder.estimate_usd`).
- **Ids:** `Lead.id`, `Interaction.id`, `Call.id`, `Deliverable.id` son `int`; ids externos
  (batch, evento de calendario, página de Notion) son `str`.
- **Enums** son `StrEnum`: `LeadStatus("contactar") == "contactar"`. Guardar en DB el `.value`.
- Los métodos devuelven **copias**: mutar un `Lead` devuelto no cambia el repositorio.
- **Excepciones** (`core.contracts.ports`): `LeadNotFound` (subclase de `KeyError`),
  `BudgetExceeded`, `BatchNotReady`; todas heredan de `ContractError`. Fase 5: `InstagramError`
  (base de `InstagramNotFound` e `InstagramPrivate`) e `InvalidInstagramUsername` (también `ValueError`).

## Tipos

| Tipo | Campos principales |
| --- | --- |
| `LeadStatus` | `nuevo`, `sugerido`, `contactar`, `contactado`, `reunion`, `cliente`, `descartado`, `mas_tarde` |
| `ServiceKind` | `landing`, `bot_whatsapp`, `recepcionista`, `ninguno` |
| `InteractionKind` | `nota`, `llamada`, `callback`, `contacto`, `estado` |
| `LeadSource` | `places`, `manual`, `voz` |
| `DeliverableStatus` | `borrador`, `enviado`, `aprobado`, `descartado` |
| `PlaceData` | `place_id`, `nombre`, `direccion`, `telefono`, `web`, `rating`, `user_rating_count`, `types`, `rubro`, `localidad` (estos dos los pone quien busca, desde el `SearchTarget`), `maps_url` |
| `Lead` | `id`, `nombre`, `status`, `place_id` (None si es manual), `rubro`, `localidad`, `direccion`, `telefono`, `web`, `rating`, `user_rating_count`, `types`, `web_check` (dict), `score` (0–100 o None), `motivo`, `servicio_sugerido`, `next_action_at`, `source`, `created_at`, `updated_at`, `refreshed_at`, `instagram` (usuario normalizado, `""` si no hay; 5.0), `brand_profile` (dict de `BrandProfile.to_dict()`; `{}` = sin analizar; 5.0), `maps_url` |
| `LeadScore` | `lead_id`, `score` (int 0–100, validado), `motivo`, `servicio_sugerido` |
| `Interaction` | `id`, `lead_id`, `kind`, `text`, `created_at`, `extra` (dict JSON) |
| `Button` | `text` + exactamente uno de `callback_data` (≤ 64 bytes) o `url` (`https://`, `tel:`, `wa.me`) |
| `ButtonRows` | `list[list[Button]]`: cada lista interna es una fila del teclado inline |
| `SentMessage` | `message_id`, `text`, `buttons`, `urgent`, `call_link` |
| `Item` | `titulo`, `base`, `fecha`, `todo_el_dia`, `estado`, `notas`, `url`, `id` |
| `Call` | `id`, `vapi_call_id`, `duracion_seg`, `costo_usd` (Decimal), `resultado`, `resumen`, `lead_id`, `transcript_url`, `nombre`, `telefono`, `callback_pendiente`, `created_at` |
| `GeneratedContent` | `content` (dict), `model` (`"sonnet"`/`"haiku"`), `economico` |
| `Deliverable` | `id`, `lead_id`, `kind`, `estado`, `preview_url`, `content`, `campos_completar`, `modelo_economico`, `created_at`, `nota` (8.T1: aviso que no es error, ej. la landing a medida falló y se armó con la plantilla; default `""`) |
| `InstagramPost` | `imagen_url`, `caption=""` |
| `InstagramProfile` | `usuario`, `bio=""`, `seguidores` (int o None), `posts` (`list[InstagramPost]`) |
| `BrandProfile` | `paleta` (`list[str]` de `#RRGGBB`, se normalizan a mayúsculas; `ValueError` si no cumplen), `estilo_fotos`, `tono`, `destacados`, `palabras_clave`, `fotos_utiles` (`list[int]`, 6.0: índices base 0 de las fotos de Instagram usables en una web —fotos reales del lugar, producto o gente; sin flyers ni gráficos con mucho texto—; default `[]`; se normaliza: sin repetidos, acepta `"2"`/`2.0`; `ValueError` si hay negativos, bool u otros tipos; los perfiles guardados sin la clave siguen andando); `to_dict()` / `BrandProfile.from_dict(d)` (ignora claves de más, tolera faltantes, valida igual) |

Helpers: `normalize_phone(tel)` (deja área + número, 10 dígitos; `"+54 9 3472 42-1234"` y
`"03472 42-1234"` dan `"3472421234"`), `ensure_aware(dt)`, `normalize_instagram_username(raw)`
(en `ports`, re-exportado: saca espacios, `@`, prefijo `instagram.com/`, query y `/` final; minúsculas;
`InvalidInstagramUsername` si no son 1–30 caracteres de letras ASCII, dígitos, `.` y `_`, p. ej. una URL de post).
Todas las implementaciones lo usan.

## Puertos

### `LeadRepository` — Agente Datos (1.D1) · puerto `lead_repository`

El CRM. `upsert_from_place` es idempotente por `place_id` y nunca pisa estado ni score; si el lugar
viene sin web, no borra la que el lead ya tenía (puede venir de su Instagram, leads-ig).
`pending_for_brief(n)` trae `sugerido` + `mas_tarde` vencidos, por score desc. `save_score`
no cambia el estado (el job 1.I3 llama después a `set_status(..., SUGERIDO)`).

Métodos: `upsert_from_place(place)`, `create_manual(nombre, telefono="", *, rubro, localidad, status=CONTACTAR, source=MANUAL)`,
`get(lead_id) -> Lead | None`, `pending_for_brief(n, now=None)`, `set_status(lead_id, status, next_action_at=None)`,
`save_score(lead_id, LeadScore)`, `list_by_status(status)`, `search(text)`, `find_by_phone(phone)`,
`stale(days, now=None)`, `add_interaction(lead_id, kind, text, **extra)`, `interactions(lead_id)`.

```python
from datetime import timedelta
from core.contracts import InteractionKind, LeadStatus
from core.contracts.registry import get_lead_repository
from django.utils import timezone

repo = get_lead_repository()
for lead in repo.pending_for_brief(5):
    print(lead.nombre, lead.score, lead.motivo, lead.maps_url)
repo.set_status(lead.id, LeadStatus.MAS_TARDE, next_action_at=timezone.now() + timedelta(days=7))
repo.add_interaction(lead.id, InteractionKind.NOTA, "Le interesa la landing")
```

#### Fase 5: Instagram y perfil de marca en `LeadRepository` — Agente Datos (5.D1)

`set_instagram(lead_id, usuario) -> Lead`: guarda `Lead.instagram` ya normalizado con
`normalize_instagram_username` (`LeadNotFound`, `InvalidInstagramUsername`); no toca `brand_profile`
salvo que cambie la cuenta. En la implementación real es la carga manual: deja el estado del
Instagram en `confirmado` (leads-ig; el estado no está en el dataclass `Lead`, lo usan el panel y
`apps.leads.ig_enriquecer`).
`save_brand_profile(lead_id, perfil: BrandProfile) -> Lead`: guarda `perfil.to_dict()` (`LeadNotFound`).
`upsert_from_place` no pisa `instagram` ni `brand_profile`.

> Parte de `LeadRepository`. `InstagramLeadRepository` queda como alias de compatibilidad
> (`InstagramLeadRepository = LeadRepository`). Chequeos: en `conformance.LEAD_REPOSITORY_CHECKS`.

### `LLMClient` — Agente IA (1.I1, 1.I2, 3.I1) · puerto `llm_client`

Claude con costos: todo pasa por `core.costs`; sin presupuesto ni para Haiku lanza
`BudgetExceeded`, y `sonnet` sin presupuesto cae a `haiku`. `collect_batch` lanza
`BatchNotReady` mientras el batch no terminó. `generate_content` devuelve
`GeneratedContent` (con `economico=True` si usó Haiku).

Métodos: `score_leads_batch(leads) -> batch_id`, `collect_batch(batch_id) -> list[LeadScore]`,
`complete(prompt, model="haiku", max_tokens=1024, system=None) -> str`,
`generate_content(kind, lead_context, schema, *, previous_error=None) -> GeneratedContent`. No valida: el llamador (3.F4) valida contra el schema y, si falla, reintenta una vez pasando los errores en `previous_error`. En `FakeLLMClient`, `contents[kind]` puede ser una lista de dicts que se devuelven en orden.

**Fase 8 (8.0).** `generate_landing_html(lead_context, fotos: list[tuple[str, bytes]], referencias: list[bytes], *, previous_error=None) -> GeneratedHtml` (`html`, `model="sonnet"`, `usd=0.0`). `fotos` son `(src, bytes)` con el `src` relativo exacto que el HTML debe usar; `referencias` son capturas de estilo. Sin presupuesto de Sonnet lanza `BudgetExceeded` (no cae a Haiku). No valida: lo hace el llamador (8.F1). Fake: `FakeLLMClient(landing_htmls=[...], landing_usd=0.0, landing_budget_exceeded=False)`; `landing_htmls` se devuelven en orden y el último se repite; vacío -> `minimal_landing_html(srcs, nombre)` (válido: un `<img>` con alt por `src`, `noindex`, sin `[COMPLETAR]`). `budget_exceeded=True` también lo lanza. `calls` registra `("generate_landing_html", {lead_context, srcs, n_referencias, model, previous_error})`. Setting `LANDING_MODO` (`html`|`plantilla`, default `html`). Chequeo en `conformance.LLM_CLIENT_CHECKS`.

**Fase 9 (9.0).** `generate_work_plan(consulta: dict) -> WorkPlan` (`markdown`, `titulo`, `model="sonnet"`, `usd=0.0`, `truncado=False`). `truncado=True` (9.I2) = el modelo se cortó por `max_tokens`; el `markdown` termina entonces con `types.AVISO_PLAN_TRUNCADO` (`> ⚠️ Este plan se cortó por largo: faltan secciones. Usá "Regenerar plan" en el admin.`). `consulta` trae `nombre, negocio, necesidad, detalle, contacto, horario, instagram, canal, pagina, creado` (`instagram` = usuario sin `@`, `""` si no hay; el modelo no ve el perfil, solo el usuario; 9.A1); su texto es dato no confiable. Solo Sonnet: sin presupuesto lanza `BudgetExceeded` (no cae a Haiku). Fake: `FakeLLMClient(work_plans=[WorkPlan, ...], work_plan_budget_exceeded=False, work_plan_truncado=False)`; se devuelven en orden y el último se repite; vacío -> plan mínimo titulado `Plan — <negocio o nombre> — <necesidad>` (con `work_plan_truncado=True` sale `truncado=True` y con el aviso). `budget_exceeded=True` también lo lanza. `calls` registra `("generate_work_plan", {consulta, model})`. Chequeo en `conformance.LLM_CLIENT_CHECKS`.

**Seguridad (2026-10-28).** `WorkPlan.revisar=False`: `True` si `types.comandos_a_revisar(markdown, instagram)` encontró comandos (`curl`, `wget`, `sh -c`, `bash`, `npx`, `pip install`, `npm i`, `base64`) o links dentro de los bloques con vallas (el link al Instagram validado de la consulta no cuenta); el `markdown` lleva entonces `types.AVISO_PLAN_REVISAR` debajo del título. `types.riesgos_en_codigo(codigo, instagram)` hace lo mismo con un bloque suelto (lo usa el panel junto al botón "Copiar"). El fake devuelve los `work_plans` tal cual.

```python
from core.contracts import BatchNotReady, LeadStatus
from core.contracts.registry import get_llm_client, get_lead_repository

llm, repo = get_llm_client(), get_lead_repository()
batch_id = llm.score_leads_batch(repo.list_by_status(LeadStatus.NUEVO))
try:
    for score in llm.collect_batch(batch_id):
        repo.save_score(score.lead_id, score)
        repo.set_status(score.lead_id, LeadStatus.SUGERIDO)
except BatchNotReady:
    pass  # reintentar en 30 min
```

### `Notifier` — Agente Telegram (1.T1) · puerto `notifier`

Mensajes solo al chat de Ulises. `send` admite filas de botones inline; `send_urgent`
suena y, con `call_link="tel:..."`, agrega los botones Llamar / WhatsApp / Lo llamo después.

```python
from core.notify import Button, get_notifier

get_notifier().send(
    "Ferretería El Tornillo · score 85",
    buttons=[[Button("Contactar", callback_data="lead:12:contactar"),
              Button("Descartar", callback_data="lead:12:descartar")]],
)
get_notifier().send_urgent("🔴 Quiere hablar ahora: Ana (Panadería)", call_link="tel:+5493472555555")
```

### `CalendarPort` — Agente Personal (4.P2) · puerto `calendar`

Disponibilidad de Ulises. El fake usa la franja lun–vie 18–21 h (Córdoba) menos los
eventos creados. `create_event` devuelve el id del evento.

```python
from core.contracts.registry import get_calendar

cal = get_calendar()
if cal.is_available(cuando):
    cal.create_event("Llamar a Ana (Panadería)", cuando, minutes=30)
```

### `PersonalContext` y `PersonalWriter` — Agente Personal (4.P1, 4.P3) · puertos `personal_context`, `personal_writer`

Lectura del contexto personal (Notion + calendario) y escritura en Notion, **solo
creación**. Son dos Protocols para que 4.P1 cierre sin 4.P3; los fakes comparten
instancia, así lo que se agrega con `add_item` aparece en `today_items`.
`today_items()` = lo de hoy (Córdoba); `week_deadlines()` = de **mañana** a hoy+7, así el
brief no repite lo de hoy. Un rango que incluye hoy y termina en la semana aparece en las dos.

```python
from core.contracts.registry import get_personal_context, get_personal_writer

for item in get_personal_context().today_items():
    print(item.base, item.titulo, item.fecha)
get_personal_writer().add_item("Académico", "Entregar TP", fecha=jueves)
```

### `CallLog` — Agente Voz (2.V3) · puerto `call_log`

Registro de llamadas de Vapi, para que Telegram (`/llamadas`, brief) no lea modelos de
`apps.voice`. `record` es idempotente por `vapi_call_id`.

Métodos: `record(call) -> Call`, `recent(n=10) -> list[Call]` (más nueva primero),
`pending_callbacks() -> list[Call]` (más vieja primero).

```python
from core.contracts.registry import get_call_log

for call in get_call_log().recent(10):
    print(call.created_at, call.duracion_seg, call.costo_usd, call.resultado)
```

#### Fase 5: `analyze_brand` en `LLMClient` — Agente IA (5.I1)

`analyze_brand(lead_context: dict, imagenes: list[bytes]) -> BrandProfile`: deduce paleta, estilo
de fotos, tono, destacados y palabras clave a partir de fotos ya descargadas y datos del lead.
Usa Haiku. `BudgetExceeded` si no hay presupuesto. Parte de `LLMClient`; `BrandLLMClient` queda como
alias de compatibilidad (`BrandLLMClient = LLMClient`). Chequeo en `conformance.LLM_CLIENT_CHECKS`.

### `InstagramSource` — Agente Datos (5.D1) · puerto `instagram_source`

Perfil público de Instagram (Apify). Cada llamada paga pasa por `core.costs` con la clave `apify`.

- `fetch(usuario) -> InstagramProfile`: normaliza con `normalize_instagram_username`.
  Lanza `InvalidInstagramUsername`, `InstagramNotFound`, `InstagramPrivate` o `BudgetExceeded`.
- `download_images(profile, max_images=9) -> list[bytes]`: bytes de las imágenes de los primeros
  `max_images` posts, en orden; las que fallen se omiten; `max_images <= 0` da `[]`. `BudgetExceeded`
  si el presupuesto no alcanza.

```python
from core.contracts import BudgetExceeded, InstagramNotFound, InstagramPrivate
from core.contracts.registry import get_instagram_source, get_lead_repository, get_llm_client

src = get_instagram_source()
try:
    profile = src.fetch("@Ferreteria.Tornillo")
except (InstagramNotFound, InstagramPrivate):
    ...  # avisar a Ulises
imagenes = src.download_images(profile)
perfil = get_llm_client().analyze_brand({"nombre": "Ferretería", "bio": profile.bio}, imagenes)
get_lead_repository().save_brand_profile(lead_id, perfil)
```

Sin entrada en `JARVIS_PORTS` usa `FakeInstagramSource`; 5.D1 la apunta a
`apps.leads.instagram.ApifyInstagramSource` (clase sin argumentos). Chequeos:
`conformance.INSTAGRAM_SOURCE_CHECKS`, `check_instagram_roundtrip(source, usuario)` (perfil
público con 3+ posts) y `check_instagram_private(source, usuario)`.

### `InstagramPhotoStore` — Agente Datos (6.D*) · puerto `instagram_photo_store` (6.0)

Fotos de Instagram de un lead guardadas en disco (para que la Fábrica las use en la web).
Protocol **aparte** de `LeadRepository` (no lo amplía, para no romper la implementación existente).

| Método | Contrato |
| --- | --- |
| `save_instagram_photos(lead_id: int, images: list[bytes]) -> list[str]` | Guarda las imágenes en orden y **reemplaza** las anteriores de ese lead (`[]` las borra). Devuelve rutas **relativas** (a `MEDIA_ROOT`), mismo orden. |
| `instagram_photos(lead_id: int) -> list[str]` | Rutas **absolutas**, en el orden guardado. `[]` si no hay o el lead no existe (no lanza `LeadNotFound`). |

El índice de `BrandProfile.fotos_utiles` apunta a la posición en esta lista (y en la lista de
bytes que recibió `analyze_brand`). Registro: `get_instagram_photo_store()`; sin entrada en
`JARVIS_PORTS` usa `FakeInstagramPhotoStore(root="/fake-media")` (rutas relativas
`instagram/<lead_id>/<n>.jpg`, atributo `photos`). Chequeos: `conformance.INSTAGRAM_PHOTO_STORE_CHECKS`
(ida y vuelta y orden, reemplazo, aislamiento entre leads, vacío y lead desconocido) y
`conformance.check_brand_profile_fotos_utiles()`.

### `ServiceBuilder` — Agente Fábrica (3.F4) · puerto `service_builder`

Arma un borrador con preview a partir de un lead. `estimate_usd` sirve para confirmar el
costo en `/armar`. `build` lanza `LeadNotFound`, `BudgetExceeded` o `ValueError` con `ninguno`.

```python
from core.contracts import ServiceKind
from core.contracts.registry import get_service_builder

builder = get_service_builder()
print("Costo estimado:", builder.estimate_usd(ServiceKind.LANDING))
d = builder.build(ServiceKind.LANDING, lead_id=12)
print(d.preview_url, d.campos_completar, d.error)
builder.get(d.id)  # releer un borrador ya armado (None si no existe)
```

`build` solo lanza antes de crear el registro; los problemas posteriores (validación doble,
compilación, Cloudflare, credenciales) quedan en `Deliverable.error` con estado `borrador` y
`preview_url` vacío. `build_path`: carpeta del build (landing) o JSON renderizado (bot, recepcionista).

### `WorkPlanWriter` — Agente Personal (9.P1) · puerto `work_plan_writer` (9.0)

Publica un plan de trabajo como página nueva en Notion (base "Planes"), solo creación.
`publish(titulo: str, markdown: str, *, propiedades: dict | None = None) -> str` devuelve la
URL de la página; si falla lanza `NotionWriteError` (`apps.personal.notion_write`).
`FakeWorkPlanWriter` guarda cada llamada en `published` (`{titulo, markdown, propiedades}`) y
devuelve `https://notion.so/fake-<n>`. `JARVIS_PORTS["work_plan_writer"]` apunta a
`apps.personal.notion_plan.NotionWorkPlanWriter` (stub hasta 9.P1). Chequeos en
`conformance.WORK_PLAN_WRITER_CHECKS`.

```python
from core.contracts.registry import get_llm_client, get_work_plan_writer

plan = get_llm_client().generate_work_plan(consulta)
url = get_work_plan_writer().publish(plan.titulo, plan.markdown, propiedades={"Estado": "nuevo"})
```

### Fase 12 (12.0) — marketing

`LLMClient.generate_guion(pieza: dict, contexto: dict, *, feedback=None, previous_error=None) -> GuionPieza`
(`data: dict`, `model="sonnet"`, `usd=0.0`). `pieza`: `idea, pilar, formato, objetivo, rubro, texto, cta,
es_demo`. `contexto`: servicios y trabajos reales del estudio + assets permitidos. `feedback`: motivo del
último rechazo. Solo Sonnet: sin presupuesto lanza `BudgetExceeded` (no cae a Haiku). No valida:
quien llama usa `core.contracts.guion.validar_guion(data, assets_dir=None) -> list[str]` (schema
`apps/marketing/remotion/guion.schema.json` + las reglas de `validar.mjs`; `[]` = válido; con
`assets_dir` también exige que existan los `assets/trabajos/...`).
`FakeLLMClient(guiones=[...], guion_usd=0.0, guion_budget_exceeded=False)` devuelve los guiones en
orden y repite el último (default `fakes.minimal_guion()`, carrusel de 3 escenas válido); `calls`
registra `("generate_guion", {pieza, contexto, feedback, previous_error, model})`.

Puerto `pieza_renderer` (`registry.get_pieza_renderer()`): `PiezaRenderer.render(guion, destino) ->
list[str]` renderiza en `MEDIA_ROOT/<destino>/` y devuelve las rutas relativas a `MEDIA_ROOT`, en orden
(`reel.mp4` o `01.png`..`NN.png`); si falla lanza `RenderError`. `FakePiezaRenderer(media_root=None,
fail=False)` escribe archivos vacíos. `JARVIS_PORTS["pieza_renderer"]` apunta a
`apps.marketing.renderer.HttpPiezaRenderer` (stub que lanza `RenderError` hasta 12.R1). Chequeos:
`conformance.check_llm_generate_guion` (en `LLM_CLIENT_CHECKS`) y `conformance.PIEZA_RENDERER_CHECKS`.

Settings: `MARKETING_ACTIVO` (bool, `false`), `MARKETING_TOPE_MENSUAL_USD` (float, 3),
`MARKETING_RENDER_URL` (`http://render:3000`), `MARKETING_RENDER_TIMEOUT_S` (int, 600),
`MARKETING_IDEAS_POR_SEMANA` (int, 5: ideas de la tanda semanal).

**Formato `historia`** (agente de marketing): `guion.schema.json` acepta `formato: "historia"` con 1–4
escenas (stills 1080×1920), sin `duracion_s` ni `subtitulo` ("una historia no admite ..."), usando los
mismos componentes (`portada/placa/celular/captura/cierre`). Cada escena puede llevar `sticker` (≤ 120
caracteres): la sugerencia del sticker de Instagram a poner a mano (encuesta / pregunta / enlace / cuenta
regresiva + texto). `sticker` solo vale en historia ("un reel/carrusel no admite sticker"). Reel y carrusel
no cambian. `validar_guion` (Python) y `validar.mjs` (Node) aplican las mismas reglas.

**Ideas** (`core/contracts/ideas.py`): `LLMClient.proponer_ideas(contexto: dict, *, cantidad: int = 5) ->
IdeasPropuestas` (`ideas: list[dict]`, `model="haiku"`, `usd=0.0`). `contexto`: resúmenes de las piezas
existentes, ranking de rendimiento, objetivos de mezcla (70/30) y valores permitidos. Solo Haiku: sin
presupuesto lanza `BudgetExceeded`. Cada idea: `idea` (≤ 120), `pilar` (educacion|demostracion|persona|
confianza), `formato` (carrusel|historia; **sin reel**: el agente no los genera ni los propone, los hace Ulises a mano), `objetivo` (descubrimiento|utilidad|confianza|negocio),
`tema` (etiqueta corta tipo slug, ≤ 40), `por_que` (≤ 200: explotar o explorar), sin campos extra.
`ideas.validar_idea(idea) -> list[str]` (`[]` = válida) lo comparten el LLM y el pipeline.
`FakeLLMClient(ideas=[...], ideas_usd=0.0, ideas_budget_exceeded=False)` devuelve copia de `ideas` (default
`fakes.minimal_ideas(cantidad)`, válidas y distintas) y registra `("proponer_ideas", {contexto, cantidad,
model})`. Chequeo: `conformance.check_llm_proponer_ideas`. `AnthropicLLMClient.proponer_ideas` es un stub
(`NotImplementedError("pendiente de T3")`).

### Settings de la Fase 9 (9.0)

`FABRICA_ACTIVA` (bool, default `false`; la lee 9.T1), `CONSULTAS_ORIGINS` (lista separada por
comas; vacío = sin CORS), `CONSULTAS_MAX_POR_IP_HORA` (int, 5), `PLANES_MAX_POR_DIA` (int, 10).

## Presupuesto (`core.costs`) — Arquitecto (0.2)

Todo gasto de API pasa por acá: `allow()` **antes** (con un estimado) y `track()`
**después** (con el costo real). Montos en `Decimal` (6 decimales); se aceptan
`int`/`float`/`str`/`Decimal` (negativos, NaN y bool → `ValueError`). "Mes" = mes
calendario en `America/Argentina/Cordoba`.

| Clave | Proveedor guardado | Techo mensual |
| --- | --- | --- |
| `anthropic:haiku` | `anthropic` (+ `metadata["modelo"]="haiku"`) | `MONTHLY_BUDGET_USD` (10) |
| `anthropic:sonnet` | `anthropic` (+ `metadata["modelo"]="sonnet"`) | `BUDGET_HARD_STOP_USD` (9) |
| `anthropic` | `anthropic` (sin modelo; se trata como Sonnet) | `BUDGET_HARD_STOP_USD` (9) |
| `google_places` | `google_places` | `BUDGET_HARD_STOP_USD` (9) |
| `vapi` | `vapi` | `BUDGET_HARD_STOP_USD` (9) |
| `apify` | `apify` | solo su tope propio `APIFY_TOPE_MENSUAL_USD` (5); el techo general no le aplica (12.0) |

- `allow(clave, estimado_usd=0) -> bool`: `True` si `month_total_general() + estimado < techo`
  (`month_total_general` = gasto de los proveedores sin tope propio; `apify` ni cuenta ni se frena
  por el techo general: solo por su tope propio).
  Con USD 9 gastados en el mes se apagan voz, Sonnet y Places; queda solo Haiku hasta USD 10.
- `track(clave, concepto, usd, **metadata) -> ApiCost`: registra el gasto (aunque se pase del
  techo: ya ocurrió). `metadata` tiene que ser JSON-serializable (tokens, `vapi_call_id`, ...).
- `month_total(now=None) -> Decimal` y `month_by_provider(now=None) -> dict[str, Decimal]`
  (siempre con `anthropic`, `google_places`, `vapi`, `apify`).
- `month_total_general(now=None)`: lo que mide el techo general (sin `apify`). Paneles, brief y
  `/gasto` muestran este total contra el techo (12.0).
- Extras: `limit_for(clave)`, `month_bounds(now)`, `to_usd(valor)`, `PROVIDER_KEYS`.
- Clave desconocida → `ValueError`. El modelo `ApiCost` (app `costs`) se ve en el Admin,
  solo lectura.
- No es atómico: dos procesos pueden pasar `allow()` a la vez. Aceptable (un usuario; el
  margen 9→10 lo absorbe).

```python
from core import costs
from core.contracts import BudgetExceeded

est = costs.to_usd("0.004")
if not costs.allow("anthropic:sonnet", est):
    modelo = "haiku"                                  # Sonnet cortado: cae a Haiku
    if not costs.allow("anthropic:haiku", est):
        raise BudgetExceeded("sin presupuesto ni para Haiku")
# ... llamada real ...
costs.track("anthropic:haiku", "score_leads", usd_real, input_tokens=1200, output_tokens=80)

if not costs.allow("vapi", 0.60):                     # 2.V2: rechazar la llamada
    ...
print(costs.month_total(), costs.month_by_provider())
```

## Registro (`core.contracts.registry`)

`get_lead_repository()`, `get_llm_client()`, `get_notifier()`, `get_calendar()`,
`get_personal_context()`, `get_personal_writer()`, `get_call_log()`, `get_service_builder()`,
`get_instagram_source()` (puerto `instagram_source`, fake por defecto) y el genérico `get(puerto)`.

- Qué implementación se usa lo decide `settings.JARVIS_PORTS` (en `core/settings/base.py`):
  `{"lead_repository": "apps.leads.repository.DjangoLeadRepository", ...}`. La ruta apunta a
  una clase o factory **sin argumentos**. Lo que no está configurado usa el fake.
- La instancia se cachea por proceso y se valida contra el Protocol (`TypeError` si no cumple).
- Cada agente deja su implementación en su app y le pasa la ruta al Despachante, que es el
  único que edita `JARVIS_PORTS`.
- Tests: `registry.override("notifier", FakeNotifier())` (context manager), `registry.reset()`,
  `registry.is_fake("notifier")`.

## Fakes (`core.contracts.fakes`)

| Fake | Estado inspeccionable / perillas |
| --- | --- |
| `FakeLeadRepository(now=None)` | `leads` (dict id → Lead) |
| `FakeLLMClient(scores, responses, contents, pending_polls, budget_exceeded, sonnet_blocked, brand)` | `calls` (incluye `analyze_brand`), `batches`; sin `scores` usa `default_score` (sin web = 85, web moderna = 20) |
| `FakeNotifier()` | `sent` (lista de `SentMessage`), `last` |
| `FakeCalendar(weekdays, start, end, tz)` | `events` |
| `FakePersonalContext(items, now, tz)` | `items`, `created` (implementa `PersonalContext` y `PersonalWriter`) |
| `FakeCallLog()` | `calls` |
| `FakeServiceBuilder(repo=None, llm=None)` | `built`; preview en `https://fake-preview.invalid/...` |
| `FakeInstagramSource(profiles, private, budget_exceeded)` | `profiles` (usuario normalizado → `InstagramProfile`), `private` (set), `calls`; `download_images` devuelve `b"fake-image:<url>"` por post |
| `FakeInstagramPhotoStore(root="/fake-media")` | `photos` (`lead_id` → `list[bytes]`) |

## Suite de conformidad (`core.contracts.conformance`)

Listas de chequeos `check_xxx(impl)` que reciben una instancia vacía: `LEAD_REPOSITORY_CHECKS`,
`LLM_CLIENT_CHECKS`, `NOTIFIER_CHECKS`, `CALENDAR_CHECKS`, `PERSONAL_CHECKS`, `CALL_LOG_CHECKS`,
y `check_service_builder_roundtrip(builder, lead_id)`. Fase 5: `INSTAGRAM_SOURCE_CHECKS`
(los chequeos de Instagram/marca ya están dentro de `LEAD_REPOSITORY_CHECKS` y `LLM_CLIENT_CHECKS`). Helper: `make_place(place_id, **campos)`.

```python
import pytest
from core.contracts import conformance
from core.contracts.fakes import FakeLeadRepository
from apps.leads.repository import DjangoLeadRepository

@pytest.fixture(params=["fake", "real"])
def repo(request, db):
    return FakeLeadRepository() if request.param == "fake" else DjangoLeadRepository()

@pytest.mark.parametrize("check", conformance.LEAD_REPOSITORY_CHECKS, ids=lambda f: f.__name__)
def test_conformidad(repo, check):
    check(repo)
```
