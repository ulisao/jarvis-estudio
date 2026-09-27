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
  `BudgetExceeded`, `BatchNotReady`; todas heredan de `ContractError`.

## Tipos

| Tipo | Campos principales |
| --- | --- |
| `LeadStatus` | `nuevo`, `sugerido`, `contactar`, `contactado`, `reunion`, `cliente`, `descartado`, `mas_tarde` |
| `ServiceKind` | `landing`, `bot_whatsapp`, `recepcionista`, `ninguno` |
| `InteractionKind` | `nota`, `llamada`, `callback`, `contacto`, `estado` |
| `LeadSource` | `places`, `manual`, `voz` |
| `DeliverableStatus` | `borrador`, `enviado`, `aprobado`, `descartado` |
| `PlaceData` | `place_id`, `nombre`, `direccion`, `telefono`, `web`, `rating`, `user_rating_count`, `types`, `rubro`, `localidad` (estos dos los pone quien busca, desde el `SearchTarget`), `maps_url` |
| `Lead` | `id`, `nombre`, `status`, `place_id` (None si es manual), `rubro`, `localidad`, `direccion`, `telefono`, `web`, `rating`, `user_rating_count`, `types`, `web_check` (dict), `score` (0–100 o None), `motivo`, `servicio_sugerido`, `next_action_at`, `source`, `created_at`, `updated_at`, `refreshed_at`, `maps_url` |
| `LeadScore` | `lead_id`, `score` (int 0–100, validado), `motivo`, `servicio_sugerido` |
| `Interaction` | `id`, `lead_id`, `kind`, `text`, `created_at`, `extra` (dict JSON) |
| `Button` | `text` + exactamente uno de `callback_data` (≤ 64 bytes) o `url` (`https://`, `tel:`, `wa.me`) |
| `ButtonRows` | `list[list[Button]]`: cada lista interna es una fila del teclado inline |
| `SentMessage` | `message_id`, `text`, `buttons`, `urgent`, `call_link` |
| `Item` | `titulo`, `base`, `fecha`, `todo_el_dia`, `estado`, `notas`, `url`, `id` |
| `Call` | `id`, `vapi_call_id`, `duracion_seg`, `costo_usd` (Decimal), `resultado`, `resumen`, `lead_id`, `transcript_url`, `nombre`, `telefono`, `callback_pendiente`, `created_at` |
| `GeneratedContent` | `content` (dict), `model` (`"sonnet"`/`"haiku"`), `economico` |
| `Deliverable` | `id`, `lead_id`, `kind`, `estado`, `preview_url`, `content`, `campos_completar`, `modelo_economico`, `created_at` |

Helpers: `normalize_phone(tel)` (deja área + número, 10 dígitos; `"+54 9 3472 42-1234"` y
`"03472 42-1234"` dan `"3472421234"`), `ensure_aware(dt)`.

## Puertos

### `LeadRepository` — Agente Datos (1.D1) · puerto `lead_repository`

El CRM. `upsert_from_place` es idempotente por `place_id` y nunca pisa estado ni score.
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

### `LLMClient` — Agente IA (1.I1, 1.I2, 3.I1) · puerto `llm_client`

Claude con costos: todo pasa por `core.costs`; sin presupuesto ni para Haiku lanza
`BudgetExceeded`, y `sonnet` sin presupuesto cae a `haiku`. `collect_batch` lanza
`BatchNotReady` mientras el batch no terminó. `generate_content` devuelve
`GeneratedContent` (con `economico=True` si usó Haiku).

Métodos: `score_leads_batch(leads) -> batch_id`, `collect_batch(batch_id) -> list[LeadScore]`,
`complete(prompt, model="haiku", max_tokens=1024, system=None) -> str`,
`generate_content(kind, lead_context, schema, *, previous_error=None) -> GeneratedContent`. No valida: el llamador (3.F4) valida contra el schema y, si falla, reintenta una vez pasando los errores en `previous_error`. En `FakeLLMClient`, `contents[kind]` puede ser una lista de dicts que se devuelven en orden.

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

- `allow(clave, estimado_usd=0) -> bool`: `True` si `month_total() + estimado < techo`.
  Con USD 9 gastados en el mes se apagan voz, Sonnet y Places; queda solo Haiku hasta USD 10.
- `track(clave, concepto, usd, **metadata) -> ApiCost`: registra el gasto (aunque se pase del
  techo: ya ocurrió). `metadata` tiene que ser JSON-serializable (tokens, `vapi_call_id`, ...).
- `month_total(now=None) -> Decimal` y `month_by_provider(now=None) -> dict[str, Decimal]`
  (siempre con `anthropic`, `google_places`, `vapi`).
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
y el genérico `get(puerto)`.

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
| `FakeLLMClient(scores, responses, contents, pending_polls, budget_exceeded, sonnet_blocked)` | `calls`, `batches`; sin `scores` usa `default_score` (sin web = 85, web moderna = 20) |
| `FakeNotifier()` | `sent` (lista de `SentMessage`), `last` |
| `FakeCalendar(weekdays, start, end, tz)` | `events` |
| `FakePersonalContext(items, now, tz)` | `items`, `created` (implementa `PersonalContext` y `PersonalWriter`) |
| `FakeCallLog()` | `calls` |
| `FakeServiceBuilder(repo=None, llm=None)` | `built`; preview en `https://fake-preview.invalid/...` |

## Suite de conformidad (`core.contracts.conformance`)

Listas de chequeos `check_xxx(impl)` que reciben una instancia vacía: `LEAD_REPOSITORY_CHECKS`,
`LLM_CLIENT_CHECKS`, `NOTIFIER_CHECKS`, `CALENDAR_CHECKS`, `PERSONAL_CHECKS`, `CALL_LOG_CHECKS`,
y `check_service_builder_roundtrip(builder, lead_id)`. Helper: `make_place(place_id, **campos)`.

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
