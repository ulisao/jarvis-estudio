# Jarvis — Fase 2: Voz web (2 agentes en paralelo)

**Agentes en paralelo:** Voz · Telegram. Cierra QA.
**Duración estimada:** 2 fines de semana.
**Requisito:** ver dependencias en la tabla de la sección 8 del master prompt.

```
Voz ─────┐
Telegram ┴──> merge ──> QA 2.Q ──> checkpoint
```

**Presupuesto de la fase:** USD 0–4/mes (Vapi por navegador, sin número).
Pasa por `core.costs` con proveedor `vapi`; se apaga sola al llegar a USD 9 en el mes.

**Criterio de corte:** en 20 llamadas de prueba (amigos, familia) la latencia y
la comprensión del acento son aceptables para Ulises, y el costo real queda
debajo de USD 0,15/min. Si no, se deja el botón apagado y se sigue con la Fase 3.

---

## Agente Voz — `apps/voice/` y `web_widget/`

### Tarea 2.V1 — Asistente en Vapi (config como código)
**Alcance:**
- `apps/voice/assistant.json` versionado con la config del asistente; comando
  `manage.py sync_vapi_assistant` que la sube por API
- Modelo: Haiku (vía Vapi); transcriber y voz en español
- **Primera frase fija:** "Hola, soy el asistente automático del estudio de Ulises.
  Esta conversación puede quedar grabada. ¿En qué te puedo ayudar?"
- Objetivo de la conversación: nombre, negocio, qué necesita, cuándo prefiere que
  lo contacten, y si quiere hablar con Ulises ahora
- Duración máxima: 5 minutos. Silencio de 20 s → cierre amable
- No promete precios ni plazos; si preguntan, "Ulises te lo confirma"

**Fuera de alcance:** números telefónicos, llamadas salientes.

**Criterio de aceptación:** el asistente queda creado en Vapi desde el comando,
idempotente.

### Tarea 2.V2 — Tools del asistente (webhook)
**Alcance:**
- Endpoint `/voice/webhook` con validación de `VAPI_WEBHOOK_SECRET`
- Tools expuestas al asistente:
  - `check_availability()` → usa `CalendarPort` (fake hasta la Fase 4: disponible
    lun–vie 18–21 h)
  - `request_human_now(nombre, negocio, telefono)` → `Notifier.send_urgent` con
    botón para llamar
  - `schedule_callback(nombre, telefono, cuando)` → crea `Interaction` y evento
    con `CalendarPort`
- Antes de aceptar la llamada, `core.costs.allow("vapi", 0.60)`; si da `False`,
  el widget muestra "dejanos tu WhatsApp" en lugar del botón

**Criterio de aceptación:** tests del webhook con payloads grabados de Vapi.

### Tarea 2.V3 — Registro de llamadas
**Alcance:**
- Modelo `Call`: `vapi_call_id`, `duracion_seg`, `costo_usd`, `resultado`,
  `resumen`, `lead` (opcional), `transcript_url`
- Evento `end-of-call-report` → guarda `Call`, `core.costs.track()` con el costo
  real que informa Vapi, intenta asociar a un `Lead` por teléfono o crea uno nuevo
  en estado `contactar`
- Borrado de transcripciones a los 30 días (tarea Celery diaria)

**Criterio de aceptación:** un reporte grabado crea `Call`, registra costo y lead.

### Tarea 2.V4 — Widget web
**Alcance:**
- `web_widget/`: snippet JS + CSS (botón flotante "Hablar con el asistente")
  usando Vapi Web SDK con la clave pública
- Consulta `/voice/status` antes de mostrarse (si el presupuesto está cortado,
  muestra link a WhatsApp)
- Página de prueba `web_widget/demo.html`
- Mobile first; pide permiso de micrófono recién al tocar el botón

**Criterio de aceptación:** llamada real de prueba desde celular funciona de punta a punta.

---

## Agente Telegram — `apps/bot/`

### Tarea 2.T1 — Avisos de voz
**Alcance:**
- Formato de `send_urgent`: "🔴 Quiere hablar ahora: <nombre> (<negocio>)" +
  botones Llamar (`tel:`) · Mandar WhatsApp (`wa.me`) · Lo llamo después
- "Lo llamo después" crea recordatorio a 2 horas
- Resumen de cada llamada terminada con link a la ficha en el admin

### Tarea 2.T2 — Comando `/llamadas`
**Alcance:** últimas 10 llamadas con duración, costo y resultado; total del mes en voz.

**Criterio de aceptación (ambas):** tests con fakes de `Notifier` y payloads grabados.

---

## Agente QA — `tests/e2e/`

### Tarea 2.Q — Integración Fase 2
**Alcance:**
- Flujo mockeado: llamada → `request_human_now` → aviso en Telegram → reporte
  de fin → `Call` + `Lead` + `ApiCost`
- Test de degradación: con gasto simulado en USD 9, `/voice/status` corta y el
  webhook rechaza
- Planilla de las 20 llamadas reales: latencia percibida, errores de comprensión,
  costo por minuto. Resultado en `PROGRESS.md`

---

## Checkpoint Fase 2

Revisión anotada en `PENDIENTES_ULISES.md`: con la planilla de las 20 llamadas,
Ulises decide si el botón queda activo o apagado. Los agentes siguen.
