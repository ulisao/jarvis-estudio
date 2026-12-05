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

## Panel Ulisao: próximas versiones (anotado el 2026-10-27, después de la Fase 11)

Ordenadas por valor/costo. Ninguna gasta API salvo las marcadas con 💲 (pasan por `core.costs`).

### Prioridad alta
1. **Embudo comercial completo:** Lead → Consulta → **Presupuesto** → Proyecto → Cobro. Modelo
   `Presupuesto` (ítems, total, moneda, estado enviado/aceptado/rechazado, vencimiento) con plantillas
   por servicio (Presencia desde $250.000, Atención desde $400.000, a medida) y botón "convertir
   consulta en proyecto". Hoy cada paso vive suelto.
2. **Cobros pendientes:** `Movimiento` con estado `pendiente/cobrado` y fecha de vencimiento; tarjeta
   "por cobrar" en el inicio y aviso en el brief cuando vence.
3. **Seguimiento que se enfría:** leads y consultas sin contacto hace N días aparecen en el inicio y en
   el brief ("hace 6 días que no le escribís a X").
4. **Brief diario más completo:** sumar la pieza de contenido del día, consultas sin responder y cobros
   vencidos.
5. **Captura rápida:** paleta de comandos (Ctrl+K) para crear tarea, idea, movimiento o contacto desde
   cualquier pantalla, y comandos del bot `/ingreso`, `/tarea` que escriban en la base.

### Prioridad media
6. **Horas por proyecto:** registro simple de horas → rentabilidad por proyecto (cobrado / horas).
7. **Ritual mensual de Instagram dentro del panel:** cargar métricas por pieza (o traerlas de
   Metricool), ranking automático de las 3 mejores y armado del mes siguiente.
8. 💲 **Borrador de caption/carrusel con Haiku** desde una pieza de Contenido (centavos por pieza).
9. 💲 **Ideas de contenido semanales** generadas a partir de las consultas y los rubros de prospección.
10. **Notificaciones en el panel** (la campanita): consulta nueva, plan listo, cobro vencido.
11. **Exportar:** finanzas a CSV, plan de trabajo a PDF/Markdown para mandarlo al cliente.
12. **Adjuntos** en proyectos y contactos (capturas, contratos), en disco del servidor y dentro del
    backup diario.

### Más adelante
13. **PWA instalable** en el celular (manifest + íconos; el panel ya es responsive).
14. **Google Calendar en las dos direcciones:** crear un compromiso en el panel crea el evento.
15. **Tablero de prospección:** conversión por rubro y localidad, costo por lead (Apify + Haiku).
16. **Historial de cambios** por registro (quién/cuándo cambió estado o montos).
17. Modo claro.

## Agente de marketing: reels y carruseles para el Instagram del estudio (anotado el 2026-10-29)
> **Actualización 2026-11-07:** Ulises no quiere que la app genere reels (los hace a mano y no se toman en cuenta). El agente quedó solo con carrusel e historia; las menciones a reels de abajo son el diseño original.
Charlado y con el visto bueno de Ulises para construirlo. Todavía sin plan ni tareas en `docs/COLA.md`.

- **Qué:** Ulisao toma las piezas del panel (Contenido, `PiezaContenido`) que tienen `formato` reel o
  carrusel y están en `estado=idea`. Arma el guion y renderiza el video MP4 (o los PNG del carrusel)
  con la estética de la marca. Las pasa a `borrador` con el archivo adjunto. Ulises las aprueba o
  rechaza en el panel y **las sube él a mano**. Nada se publica solo y nada responde mensajes.
- **Las historias quedan afuera:** las hace Ulises (fotos y videos suyos, encuestas).
  **Actualización 2026-11-06:** las historias entraron (1–4 placas con sugerencia de sticker en `stickers.txt`), y la **Fase 2** (aprender qué funciona sin saturar) se implementó **a mano**: métricas cargadas en el panel, mix 70/30, tope de 2 piezas seguidas del mismo tema, similitud contra lo ya subido y tanda semanal de ideas. **Sin Apify**.
- **Fuentes:**
  - El playbook `Plan_Instagram_Estudio_Baretta_2026.pdf`, en la raíz del repo y sin trackear. Fija
    los 4 pilares, la voz (lista de sí y no), los guiones de reel de 0–30 s y de carrusel, el
    checklist y la regla de no inventar casos, clientes ni métricas (una demo se marca como demo).
  - Las ideas del banco de Contenido del panel.
  - Los proyectos y la web (`sitio/`).
  - Los logos de `marca/`.
- **Estética:** la de las historias que Claude diseñó en el canvas
  https://claude.ai/artifact/FkPmvDgb5WiNaezLLWaoE3 (`WebsStory`, `QuienSoy`, etc.).
  - Fondo `#24213A` y resplandores radiales violeta y ámbar.
  - Geist (títulos de 600, enormes y apretados) y Geist Mono (etiquetas `[ Proyectos ]`, textos).
  - Texto `#DDD8D0` y `#F1EEE8`.
  - El orbe con `conic-gradient` (`#E59AD9 → #FF94C0 → #FFB47E → #CFDDA2 → #8FE6F2 → #9CB8FF → #A88CFF`)
    con glow, y la firma "Baretta".
  - Nada de robots ni hologramas (lo prohíbe el playbook).
- **Cómo (decidido en la charla):**
  - Video desde código con **Remotion** (React → MP4), renderizado en el servidor de Oracle
    (Chromium + ffmpeg en ARM; los 12 GB alcanzan).
  - **Componentes de marca fijos:** portada, placa de texto, mockup de celular, captura con zoom,
    subtítulos y cierre con logo.
  - **Sonnet solo escribe un guion JSON** (escenas, textos, duración y qué componente va en cada una)
    validado con un schema. No escribe código libre: es la lección de las landings, donde el
    resultado libre salía inconsistente.
  - Los carruseles salen del mismo pipeline como PNG de 1080×1350.
  - Los skills de Claude Code (`remotion`, `brag`) **no** corren dentro de Jarvis: sirven para
    prototipar los componentes, no en producción.
- **Reels de demo real (híbrido):** Ulises sube una grabación de pantalla cruda de unos 20 s y el
  agente le agrega la intro, los subtítulos y el cierre con la marca.
- **Descartado:** IA generativa de video (Veo, Sora y similares), por cara, genérica y contraria al
  playbook. También la publicación automática con la Graph API de Meta: es frágil (tokens que vencen
  a los 60 días, app de Meta) y Ulises quiere subir él.
- **Costos estimados:**
  - Guion con Sonnet 5.5 (USD 2/10 por M tokens): ~USD 0,05–0,30 por pieza.
  - Con 4 reels y 4 carruseles por mes, más rehechos: ~USD 1–4 por mes. El render es gratis.
  - **Tope propio** como `PLANES_TOPE_MENSUAL_USD` (p. ej. `MARKETING_TOPE_MENSUAL_USD=3`).
  - Ojo con el techo general de USD 10 de `core.costs`: suma Apify (~3,5–4,8, que es gratis en
    plata real porque entra en sus USD 5 de regalo) más Anthropic. Con marketing, un mes cargado
    llega al techo y empieza a cortar los planes de consultas. Decidir antes de prenderlo si el
    techo cuenta a Apify o si se sube a USD 20 (permitido "si es muy necesario").
- **Fase 2 (cuando el contenido convenza):**
  - Con Apify (`apify~instagram-profile-scraper`, ~USD 0,003 por perfil), scrapear una vez por
    semana el perfil del estudio para ver a qué posts les va mejor.
  - **Apify solo ve likes, comentarios y reproducciones.** Guardados, compartidos, alcance y
    consultas iniciadas están solo en Insights: Ulises los anota a mano en `resultado` (o en un
    campo nuevo) durante el ritual mensual.
  - El cruce se hace por `PiezaContenido.link` (la URL del post) contra `pilar`, `formato` y
    `objetivo`. Se aprende **en qué terreno apuntar**, nunca a copiar textos.
  - **Antisaturación en código, no en el prompt:**
    - ~70% de lo nuevo va hacia lo que funciona y ~30% explora.
    - Nunca más de 2 piezas seguidas del mismo tema.
    - Se bloquea la similitud alta con los últimos N posts.
  - No sacar conclusiones antes de ~8 semanas de datos (lo dice el playbook).
- **Dueños probables:** una app nueva (`apps/marketing/`, con el proyecto Remotion adentro o en
  `templates_repo/`). El panel (`apps/panel/`) muestra el video y los botones de aprobar y rechazar.
  IA (`apps/llm/`) pone el prompt del guion.
