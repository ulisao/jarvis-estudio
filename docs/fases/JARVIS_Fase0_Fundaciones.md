# Jarvis — Fase 0: Fundaciones (Arquitecto, solo)

**Agentes:** solo Arquitecto. En modo autónomo, las fases siguientes arrancan
cuando 0.2 y 0.3 están hechas; la revisión de Ulises va a `PENDIENTES_ULISES.md`
(ver master prompt, 7.1).
**Duración estimada:** 1 fin de semana (6–8 h).
**Por qué va sola:** todo lo que viene después programa contra estos contratos.
Si el contrato cambia a mitad de la Fase 1, se rompen 3 agentes a la vez.

---

### Tarea 0.1 — Esqueleto del proyecto y Docker Compose
**Objetivo:** `docker compose up` levanta todo vacío y funcionando.

**Alcance:**
- Proyecto Django 5 `jarvis` con settings divididos (`base`, `dev`, `prod`) leyendo `.env`
- Servicios en `docker-compose.yml`: `web` (Django + gunicorn), `worker` (Celery),
  `beat` (Celery beat), `postgres:16`, `redis:7`
- Apps vacías creadas: `leads`, `llm`, `bot`, `voice`, `factory`, `personal`
- `.env.example` con TODAS las variables que se van a usar (claves vacías):
  `ANTHROPIC_API_KEY`, `GOOGLE_PLACES_KEY`, `TELEGRAM_BOT_TOKEN`,
  `TELEGRAM_OWNER_CHAT_ID`, `NOTION_TOKEN`, `VAPI_PUBLIC_KEY`, `VAPI_PRIVATE_KEY`,
  `VAPI_WEBHOOK_SECRET`, `CLOUDFLARE_API_TOKEN`, `MONTHLY_BUDGET_USD=10`,
  `BUDGET_HARD_STOP_USD=9`
- pytest + pytest-django configurados, un test trivial en verde
- `CLAUDE.md` con: stack, estructura, reglas de carpetas por agente, cómo correr tests
- `PROGRESS.md` vacío con una sección por fase

**Fuera de alcance:** cualquier lógica de negocio.

**Criterio de aceptación:**
- `docker compose up` sin errores; `/admin` accesible con un superusuario
- `docker compose run web pytest` en verde

---

### Tarea 0.2 — Guard de presupuesto (`core/costs`)
**Objetivo:** ningún agente puede gastar plata sin pasar por acá. Es la pieza
que hace cumplir los USD 10/mes.

**Alcance:**
- Modelo `ApiCost`: `fecha`, `proveedor` (anthropic, google_places, vapi),
  `concepto`, `usd` (Decimal, 6 decimales), `metadata` (JSON)
- `core.costs.allow(proveedor, estimado_usd) -> bool`: devuelve `False` si
  `gastado_mes + estimado >= BUDGET_HARD_STOP_USD`, o si el proveedor está
  apagado por la regla de degradación (ver abajo)
- `core.costs.track(proveedor, concepto, usd, **metadata)`
- `core.costs.month_total()` y `month_by_provider()`
- Regla de degradación: al pasar USD 9 → `vapi` y `anthropic:sonnet` devuelven
  `False`; `anthropic:haiku` sigue permitido hasta USD 10
- Registrado en el Django Admin, solo lectura

**Criterio de aceptación:**
- Tests: simular gastos hasta 8,99 / 9,00 / 9,99 / 10,00 y verificar qué
  proveedores quedan permitidos en cada caso

---

### Tarea 0.3 — Contratos (`core/contracts` + `docs/CONTRATOS.md`)
**Objetivo:** que cada agente de la Fase 1 en adelante pueda programar sin
esperar a los otros.

**Alcance:** definir como `typing.Protocol` + dataclasses, con un fake en memoria
para cada uno en `core/contracts/fakes.py`:

| Interfaz | Métodos | Implementa |
| --- | --- | --- |
| `LeadRepository` | `upsert_from_place(place) -> Lead`, `pending_for_brief(n) -> list[Lead]`, `set_status(lead_id, status, next_action_at=None)`, `get(lead_id)` | Agente Datos |
| `LLMClient` | `score_leads_batch(leads) -> batch_id`, `collect_batch(batch_id) -> list[LeadScore]`, `complete(prompt, model="haiku", max_tokens) -> str` | Agente IA |
| `Notifier` | `send(text, buttons=None)`, `send_urgent(text, call_link=None)` | Agente Telegram |
| `CalendarPort` | `is_available(dt) -> bool`, `create_event(title, start, minutes)` | Agente Personal (Fase 4); fake hasta entonces |
| `PersonalContext` | `today_items() -> list[Item]`, `week_deadlines() -> list[Item]` | Agente Personal |
| `ServiceBuilder` | `build(kind, lead_id) -> Deliverable` | Agente Fábrica |

- Dataclasses: `PlaceData`, `Lead`, `LeadScore` (score 0–100, motivo, servicio_sugerido),
  `Item`, `Deliverable`
- Estados de lead (enum): `nuevo`, `sugerido`, `contactar`, `contactado`,
  `reunion`, `cliente`, `descartado`, `mas_tarde`
- `docs/CONTRATOS.md` explica cada interfaz en 2–3 líneas y muestra un ejemplo de uso

**Criterio de aceptación:**
- Cada fake pasa un test básico de ida y vuelta
- Revisión de `CONTRATOS.md` anotada en `PENDIENTES_ULISES.md` (no bloquea)

---

### Tarea 0.4 — Túnel y webhook de prueba
**Objetivo:** confirmar que Telegram y Vapi van a poder llegar al homelab.

**Alcance:**
- Servicio `cloudflared` en el compose, con token en `.env`
- Endpoint `/healthz` público vía el túnel
- Documentar en `CLAUDE.md` la URL pública y cómo rotar el token

**Criterio de aceptación (agente):** el servicio `cloudflared` está en el compose y
`/healthz` responde 200 en local.
**Parte humana:** poner el token del túnel en `.env` y probar
`curl https://<subdominio>/healthz` desde fuera de la red.

---

## Checkpoint Fase 0

Anotar en `PENDIENTES_ULISES.md` una revisión de: modelo de datos, `CONTRATOS.md`,
estructura y compose. En modo autónomo la Fase 1 arranca igual.
