# Jarvis — Fase 4: Asistente personal (2 agentes en paralelo)

**Agentes en paralelo:** Personal · Telegram. Cierra QA.
**Duración estimada:** 2 fines de semana.
**Requisito:** ver dependencias en la tabla de la sección 8 del master prompt.
4.P1, 4.P2 y 4.P4 pueden arrancar apenas terminan 0.1 y 0.3.

```
Personal ─┐
Telegram ─┴──> merge ──> QA 4.Q ──> checkpoint
```

**Presupuesto de la fase:** USD 0–2/mes (Haiku para el brief; Whisper y Piper locales).

**Criterio de corte:** Ulises lo usa 5 de cada 7 días durante un mes. Si no, se
simplifica el brief en vez de sumar funciones.

---

## Agente Personal — `apps/personal/`

### Tarea 4.P1 — Lectura de Notion
**Alcance:**
- Cliente de Notion API con la integración conectada a "Mi Vida - Jarvis"
- Mapeo configurable (modelo `NotionSource` en el admin): qué base, qué
  propiedad es la fecha, cuál el título, cuál el estado
- Bases iniciales: Académico, Compromisos y agenda, Trabajo, Rutina y hábitos
- Implementación real de `PersonalContext`: `today_items()`, `week_deadlines()`
- Caché de 10 minutos para no pegarle a Notion en cada mensaje

**Fuera de alcance:** escribir en Notion (va en 4.P3).

**Criterio de aceptación:** con respuestas grabadas de la API de Notion, devuelve
items del día y vencimientos de la semana ordenados.

### Tarea 4.P2 — Calendario
**Alcance:**
- Implementación real de `CalendarPort` con Google Calendar (OAuth de una sola
  cuenta, token guardado cifrado)
- `is_available(dt)`: libre si no hay evento y está dentro de la franja
  configurada (por defecto lun–vie 18–21 h)
- Reemplaza el fake que venía usando el Agente Voz

**Criterio de aceptación:** tests con respuestas grabadas; el webhook de voz de
la Fase 2 sigue pasando sus tests con la implementación real mockeada.

### Tarea 4.P3 — Escritura en Notion
**Alcance:**
- `add_item(base, titulo, fecha=None, notas=None)` para Ideas, Compromisos y
  Académico
- Nunca borra ni edita páginas existentes

**Criterio de aceptación:** test de que solo se usan endpoints de creación.

### Tarea 4.P4 — Voz local (STT y TTS)
**Alcance:**
- Servicio `stt` en el compose con faster-whisper (modelo `small`, idioma `es`)
- Servicio `tts` con Piper y una voz en español
- Funciones `transcribe(audio_path) -> str` y `speak(text) -> ogg_path`
- Si el homelab no tiene GPU, confirmar que `small` en CPU transcribe un audio
  de 30 s en menos de 15 s; si no, bajar a `base`

**Criterio de aceptación:** audio de prueba de 30 s transcrito y respuesta en .ogg generada.

---

## Agente Telegram — `apps/bot/`

### Tarea 4.T1 — Brief unificado
**Alcance:**
- `daily_brief` pasa a las 07:30 y une: hoy (Notion + calendario), vencimientos
  de la semana, top 3 leads, llamadas pendientes de devolver, gasto del mes
- Haiku solo redacta el resumen de 3 líneas del principio; el resto es plantilla
  fija (más barato y predecible)

### Tarea 4.T2 — Audios y lenguaje natural
**Alcance:**
- Audio de Telegram → `transcribe` → Haiku clasifica la intención con salida JSON:
  `recordatorio`, `idea`, `nota_lead`, `pregunta`, `otro`
- `recordatorio` / `idea` → `add_item` en Notion y confirma
- `nota_lead` → busca el lead y crea `Interaction` (pide confirmación si hay más de un match)
- `pregunta` → responde con contexto de `PersonalContext` + CRM
- Si Ulises manda `/voz on`, las respuestas también llegan como audio con Piper

**Criterio de aceptación (ambas):** tests con fakes; 10 audios reales de prueba
clasificados bien al menos 8 veces.

---

## Agente QA — `tests/e2e/`

### Tarea 4.Q — Integración final
**Alcance:**
- Brief unificado de punta a punta con todo mockeado
- Audio "recordame el TP del jueves" → página creada en Académico
- Revisión de costos del mes completo con todas las fases activas: debe quedar
  bajo USD 10. Si no, informe de qué recortar en `PROGRESS.md`
- Checklist legal del doc (sección Legal) verificado punto por punto
