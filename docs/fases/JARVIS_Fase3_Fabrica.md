# Jarvis — Fase 3: Fábrica de servicios (2 agentes en paralelo)

**Agentes en paralelo:** Fábrica · IA. Cierra QA.
**Duración estimada:** 3 fines de semana.
**Requisito:** ver dependencias en la tabla de la sección 8 del master prompt.
3.F1 y 3.F2 pueden arrancar apenas termina 0.1.

```
Fábrica ─┐
IA ──────┴──> merge ──> QA 3.Q ──> checkpoint
```

**Presupuesto de la fase:** USD 1–2/mes (4 borradores con Sonnet).

**Criterio de corte:** en 3 casos reales, el borrador sale utilizable en menos de
1 hora (generación + revisión de Ulises). Si Ulises reescribe más de la mitad,
la plantilla se simplifica antes de seguir.

---

## Agente Fábrica — `apps/factory/` y `templates_repo/`

### Tarea 3.F1 — Plantilla landing
**Alcance:**
- `templates_repo/landing/`: Next.js estático (export), una página
- Todo el contenido sale de `content.json`: nombre, rubro, eslogan, servicios (3–6),
  horarios, dirección, WhatsApp, colores primario y secundario, textos de secciones
- Secciones fijas: hero, servicios, sobre nosotros, reseñas (texto que carga Ulises,
  nunca inventadas), ubicación (embed de Maps), botón flotante de WhatsApp
- Mobile first, Lighthouse > 90 en móvil
- Validación de `content.json` con JSON Schema en `templates_repo/landing/schema.json`

**Criterio de aceptación:** con un `content.json` de ejemplo, `npm run build` genera
el sitio sin errores.

### Tarea 3.F2 — Plantilla bot de WhatsApp
**Alcance:**
- `templates_repo/bot_whatsapp/`: flujo exportado de n8n (JSON) para preguntas
  frecuentes (horarios, dirección, precios cargados, derivar a humano)
- Parametrizado por `content.json` con el mismo formato base que la landing +
  lista de preguntas frecuentes
- README con cómo conectarlo a la API oficial de WhatsApp Business del cliente
  (nunca a un WhatsApp personal)

**Criterio de aceptación:** el flujo importa en un n8n local limpio.

### Tarea 3.F3 — Plantilla recepcionista IA
**Alcance:** `templates_repo/recepcionista/assistant.json` derivado del asistente
de la Fase 2, parametrizado por negocio. Si la Fase 2 se frenó, esta tarea queda
en `PROGRESS.md` como pendiente y no bloquea.

### Tarea 3.F4 — Builder y preview
**Alcance:**
- Implementación de `ServiceBuilder.build(kind, lead_id)`:
  1. Arma el contexto del lead (ficha + `web_check` + notas)
  2. Pide el `content.json` a `LLMClient` (tarea 3.I1)
  3. Valida contra el schema; si falla, un reintento con el error
  4. Copia la plantilla a `builds/<lead>-<fecha>/`, compila, sube a Cloudflare Pages
     como proyecto preview
- Modelo `Deliverable` (según contrato) con `preview_url`, `estado`
  (borrador, enviado, aprobado, descartado)
- Los previews de más de 60 días se borran de Cloudflare Pages

**Criterio de aceptación:** con `LLMClient` fake, un lead de fixture termina en una
URL de preview válida (Cloudflare mockeado en tests; una corrida real manual).

---

## Agente IA — `apps/llm/`

### Tarea 3.I1 — Generación de contenido
**Alcance:**
- `generate_content(kind, lead_context, schema) -> dict` con Sonnet
- Prompts en `apps/llm/prompts/content_<kind>.md`
- Reglas del prompt: nunca inventar reseñas, precios ni premios; campos que no
  se pueden inferir quedan como `"[COMPLETAR]"` para que Ulises los vea
- Si `core.costs` corta Sonnet, usa Haiku y marca el `Deliverable` como
  "generado con modelo económico"

**Criterio de aceptación:** con respuestas grabadas, la salida valida contra los
schemas de 3.F1 y 3.F2; test específico de que no aparecen reseñas inventadas.

---

## Agente Telegram (tarea chica, puede hacerla el orquestador)

### Tarea 3.T1 — Comando `/armar`
**Alcance:** `/armar landing <lead>` (o `bot`, `recepcionista`) → confirma costo
estimado → dispara el build en Celery → devuelve el link del preview y la lista
de campos `[COMPLETAR]`.

---

## Agente QA — `tests/e2e/`

### Tarea 3.Q — Integración Fase 3
**Alcance:**
- `/armar landing` de punta a punta con Anthropic y Cloudflare mockeados
- Test de que nada se envía al cliente: el flujo termina en un link para Ulises
- 3 casos reales con leads de verdad: tiempo total y cuánto reescribió Ulises,
  anotado en `PROGRESS.md`
