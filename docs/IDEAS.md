# Ideas para más adelante

Cosas que no están planificadas pero conviene no olvidar. Cuando una se decide, pasa
a `docs/COLA.md` como tarea.

## Ampliar la zona de prospección
- **Qué:** si la prospección funciona bien en la zona actual, buscar también en
  ciudades más lejanas.
- **Ya se puede hoy, sin código:** Admin → Leads → *Búsquedas (Places)*. Cada fila
  es un `SearchTarget` (rubro + localidad con provincia, ej. `ferretería` +
  `Bell Ville, Córdoba`). `prospect_weekly` (domingos 02:00) busca todas las filas
  con `activo` tildado. La semilla inicial es Marcos Juárez + 5 vecinas × 8 rubros
  = 48 filas (`apps/leads/migrations/0003_seed_searchtargets.py`).
- **Límite real:** el cupo de Places (`PLACES_MONTHLY_REQUEST_LIMIT`, 900 requests
  por mes) y el presupuesto de USD 10 (más leads = más puntuación con Haiku). Cada
  ciudad nueva con los 8 rubros suma 8 búsquedas por semana, más los detalles de
  cada comercio nuevo. Mirar `/gasto` antes y después de ampliar.
- **Mejora posible (chica):** acción en el admin "agregar localidad con todos los
  rubros" para no cargar 8 filas a mano. Dueño: agente Datos (`apps/leads/`).

## Volver a prender la voz local
- **Qué:** audios por Telegram (Whisper) y respuestas en audio (Piper, `/voz on`).
- **Cuándo:** con un servidor con más CPU/RAM. El código de 4.P4 está completo;
  se levanta con `docker compose --profile voice up -d`. Falta reconectar la parte
  de audio de 4.T2 en `apps/bot/` (hoy responde "la voz está desactivada").

## Otras vías de prospección (además de Google Places)
- **Problema:** muchos comercios de pueblo no están en Google Places o tienen la
  ficha abandonada; Places solo trae los que Google conoce.
- **Ya existe:** `Lead.source` acepta `manual` (y `voz`); se carga a mano desde el admin.
- **Propuesta 1 (prioridad):** cargar un lead por Telegram, p. ej.
  `/lead Panadería Juan, Marcos Juárez`; Haiku completa rubro/localidad y queda
  como `source=manual` para puntuar con el resto. Encaja con que Ulises recorre la
  zona en persona. Dueños: Telegram (`apps/bot/`) + Datos (`apps/leads/`).
- **Propuesta 2:** OpenStreetMap (Overpass API, gratis) como segunda fuente
  automática; en pueblos chicos suele tener menos comercios que Google.
- **Descartado:** scrapear Instagram/Facebook (sin API de búsqueda; viola sus términos).

## Respuesta útil para mensajes "otro"
- **Problema:** un mensaje libre que no es recordatorio/idea/nota/pregunta (p. ej.
  "¿qué podés hacer?") recibe "no te entendí", que parece una falla.
- **Propuesta:** para la intención `otro`, contestar con ejemplos de lo que entiende
  (los 4 tipos + `/help`). Sin costo extra de LLM. Dueño: Telegram (`apps/bot/natural.py`).

## Rediseñar la plantilla de landing (Fábrica)
- **Problema (2026-10-15, primera prueba real de `/armar landing`):** la landing sale
  muy básica: hero de color, 4 tarjetas de texto, "sobre nosotros" y ubicación, sin
  ninguna imagen. Es lo que se le muestra al comercio para venderle: así no vende.
- **Propuesta:** rediseño de `templates_repo/` (landing): fotos de stock por rubro,
  mejor tipografía y jerarquía, botón de WhatsApp destacado, mapa, sección de
  reseñas cuando el lead las tenga (Places). Sin inventar datos del comercio.
- **Prioridad:** alta, antes de usar `/armar` con clientes reales. Dueño: Fábrica
  (`apps/factory/`, `templates_repo/`).
