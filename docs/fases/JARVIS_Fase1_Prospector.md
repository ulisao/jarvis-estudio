# Jarvis — Fase 1: Prospector + brief (3 agentes en paralelo)

**Agentes en paralelo:** Datos · IA · Telegram. Cierra QA.
**Duración estimada:** 2–3 fines de semana.
**Requisito:** tareas 0.2 y 0.3 hechas (en modo autónomo no hace falta la aprobación). Cada agente trabaja en su worktree,
una rama por tarea (`fase1/datos/1.D2`, etc.), contra los fakes de `core/contracts/fakes.py`.

```
Datos ──┐
IA ─────┼──> merge ──> QA 1.Q ──> checkpoint
Telegram┘
```

Ninguna tarea de un agente depende de que otro haya terminado: se unen recién en el merge.

**Criterio de corte de la fase (lo evalúa Ulises, no un agente):** 10 leads útiles
por semana y al menos 1 reunión conseguida en 6 semanas de uso. Si no, se frena
y se vende a mano.

---

## Agente Datos — `apps/leads/`

### Tarea 1.D1 — Modelos del CRM
**Alcance:**
- Modelos `Lead` e `Interaction` según el contrato (campos del doc, sección
  "Modelo de datos"). `Lead.place_id` único.
- Django Admin con filtros por estado, rubro, localidad y score; orden por score
  desc; acción masiva "marcar descartado"
- Implementación real de `LeadRepository`

**Criterio de aceptación:** tests del repositorio pasando con la misma suite que
usa el fake (el test se parametriza con fake y real).

### Tarea 1.D2 — Cliente de Google Places
**Alcance:**
- `search(rubro, localidad) -> list[PlaceData]` con Places API (New) Text Search
- **Field mask mínima:** `places.id,places.displayName,places.formattedAddress,
  places.nationalPhoneNumber,places.websiteUri,places.rating,places.userRatingCount,
  places.types`. No pedir fotos ni reviews (suben de SKU y precio).
- Contador mensual de requests; si pasa 900 en el mes, no hace más búsquedas
  (margen bajo las 1.000 gratis). Igual pasa por `core.costs.allow()`.
- Config de rubros y localidades en un modelo `SearchTarget` editable desde el admin.
  Semilla: Marcos Juárez + 5 localidades vecinas; rubros: gastronomía, ropa,
  ferretería, estética, veterinaria, inmobiliaria, gimnasio, taller mecánico.

**Criterio de aceptación:** con respuesta grabada (fixture JSON), crea leads sin
duplicar al correrlo dos veces.

### Tarea 1.D3 — Chequeo técnico de webs
**Alcance:**
- Para cada lead con `web`: status HTTP, HTTPS, tiene meta viewport, tiempo de
  respuesta, link a `wa.me` o `api.whatsapp.com`, año en el footer si hay
- Guardar resultado en `Lead.web_check` (JSON). Timeout 8 s, 1 reintento,
  User-Agent identificable
- Sin web → `web_check = {"exists": false}` (es una señal fuerte de oportunidad)

**Fuera de alcance:** Lighthouse o scraping profundo.

**Criterio de aceptación:** tests con un servidor local falso para cada caso.

### Tarea 1.D4 — Job semanal de prospección
**Alcance:**
- Tarea Celery `prospect_weekly` (domingos 02:00): recorre `SearchTarget`,
  llama a Places, deduplica, corre chequeo de web, deja leads en estado `nuevo`
- Refresco: leads de más de 30 días se vuelven a consultar por `place_id`
  (respeta los términos de Google, ver Legal en el doc)

**Criterio de aceptación:** corrida completa con Places mockeado, idempotente.

---

## Agente IA — `apps/llm/`

### Tarea 1.I1 — Cliente Anthropic con costos
**Alcance:**
- Implementación de `LLMClient` con el SDK oficial
- Alias: `haiku` → `claude-haiku-4-5`, `sonnet` → `claude-sonnet-5`
- Cada llamada: `core.costs.allow()` antes (estimando por tokens de entrada)
  y `track()` después con los tokens reales de `usage`
- Si `allow()` da `False` con `sonnet`, cae a `haiku` y lo loguea; si da `False`
  con `haiku`, lanza `BudgetExceeded`
- Prompt caching activado para system prompts fijos

**Criterio de aceptación:** tests con cliente mockeado verifican el cálculo de
costo (USD 1/5 por millón Haiku; USD 2/10 Sonnet; Batch a mitad).

### Tarea 1.I2 — Puntuación de leads por Batch API
**Alcance:**
- `score_leads_batch(leads)` arma un request por lead con: rubro, rating, cantidad
  de reseñas, `web_check`. Salida JSON estricta: `score` (0–100), `motivo`
  (una línea), `servicio_sugerido` (landing | bot_whatsapp | recepcionista | ninguno)
- `collect_batch()` parsea, valida con pydantic, descarta respuestas inválidas y lo registra
- Prompt en `apps/llm/prompts/score_lead.md` (versionado, no hardcodeado)
- Criterios en el prompt: sin web o web rota = alto; pocas reseñas con buen rating
  = medio-alto; cadena grande o franquicia = bajo

**Criterio de aceptación:** 10 leads de fixture dan JSON válido; un lead sin web
puntúa más que uno con web moderna (test con respuestas grabadas).

### Tarea 1.I3 — Job de puntuación
**Alcance:** tarea Celery `score_pending` (domingos 04:00) toma leads `nuevo`,
manda un batch, y `collect_scores` (cada 30 min hasta completar) guarda scores y
pasa los leads a `sugerido`.

**Criterio de aceptación:** flujo completo con fakes de repositorio y de API.

---

## Agente Telegram — `apps/bot/`

### Tarea 1.T1 — Bot base y seguridad
**Alcance:**
- Webhook en `/tg/<secreto>` (secreto en `.env`), validado con el header
  `X-Telegram-Bot-Api-Secret-Token`
- **Solo responde a `TELEGRAM_OWNER_CHAT_ID`.** Cualquier otro chat: ignorar sin responder
- Implementación real de `Notifier` (`send` con inline buttons; `send_urgent`
  con notificación no silenciosa y botón `tel:` si hay número)

**Criterio de aceptación:** test de que un mensaje de otro chat_id no genera respuesta.

### Tarea 1.T2 — Brief diario de leads
**Alcance:**
- Tarea Celery `daily_brief` (lunes a viernes 08:00, zona America/Argentina/Cordoba)
- Top 5 de `pending_for_brief(5)`: nombre, rubro, localidad, score, motivo,
  servicio sugerido, link a Maps
- Botones por lead: Contactar · Descartar · Más tarde (7 días)
- Al final: gasto del mes (`core.costs.month_total()`) vs USD 10

**Criterio de aceptación:** con el fake de `LeadRepository`, el mensaje sale bien
formateado y los botones cambian el estado.

### Tarea 1.T3 — Comandos
**Alcance:** `/pendientes` (leads en `contactar` con fecha), `/lead <texto>`
(busca por nombre y muestra ficha + historial), `/nota <lead_id> <texto>`
(crea `Interaction` manual), `/gasto` (desglose por proveedor), `/buscar ahora`
(dispara `prospect_weekly` manualmente, pide confirmación).

**Criterio de aceptación:** cada comando tiene test con fakes.

---

## Agente QA — `tests/e2e/`

### Tarea 1.Q — Integración Fase 1
**Alcance:**
- Después del merge: flujo completo con Places y Anthropic mockeados a nivel HTTP
  (respx/responses), Telegram mockeado
- Prospección → puntuación → brief → tocar "Contactar" → aparece en `/pendientes`
- Verificar que `ApiCost` registró los gastos esperados
- Una corrida real mínima (1 rubro × 1 localidad, 1 batch real) con las claves
  de Ulises, para medir costo real

**Criterio de aceptación:** suite e2e en verde + informe en `PROGRESS.md` con el
costo real de la corrida.

---

## Checkpoint Fase 1

Revisión de Ulises anotada en `PENDIENTES_ULISES.md`. El criterio de corte (usar
el brief real 2 semanas y conseguir reuniones) lo evalúa él después; los agentes
siguen con las fases siguientes.
