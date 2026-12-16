# Agente de marketing (Ulisao): cómo se usa

Genera piezas para el Instagram del estudio (**carrusel e historia**; los reels los hacés a mano y el agente no los genera ni los tiene en cuenta), aprende de las
métricas que cargás a mano y propone ideas nuevas cada semana. **Nada se publica solo**: subís
las piezas aprobadas vos.

Todo está apagado por defecto (`MARKETING_ACTIVO=false`). El render (Remotion) y su estética
están en [`remotion/README.md`](remotion/README.md).

## Puesta en marcha (una vez, en el VPS)

1. Levantar el servicio de render: `docker compose up -d render` (red interna, sin puertos).
   Probar un render real en Oracle arm64 antes de confiar en él.
2. En `.env`: `MARKETING_ACTIVO=true` (y, si hace falta, `MARKETING_TOPE_MENSUAL_USD`,
   `MARKETING_IDEAS_POR_SEMANA`, `MARKETING_RENDER_URL`). Reiniciar `web`, `worker` y `beat`.

## Generar y aprobar una pieza

1. Panel → **Contenido** → abrir una pieza en estado `idea` con formato carrusel o historia (un reel no tiene Generar y el generar devuelve 400).
2. **Generar**: Sonnet escribe el guion, se valida, se renderiza y la pieza pasa a `borrador`.
   Te llega un aviso por Telegram con el costo.
3. Revisá las placas (las historias traen la sugerencia de sticker de cada placa y
   un `stickers.txt` en la descarga). Descargá el ZIP.
4. **Aprobar** si está bien, o **Rechazar** con un motivo: la pieza vuelve a `idea` y **Rehacer**
   le manda ese motivo a Sonnet como feedback.
5. Opcional: subí antes una grabación de pantalla (mp4 o mov, ≤ 60 MB, ≤ 40 s) en la ficha; se guarda
   como `grabacion.mp4|mov` y el guion puede usarla en una placa `captura`.

## Sin reels (2026-11-07)

El agente solo trabaja con **carrusel e historia**: no genera reels, no los propone (`validar_idea` los
rechaza y `filtrar_ideas` los descarta) y los reels existentes (catálogo viejo o hechos a mano) **no se
toman en cuenta**: ni en el contexto de no repetir, ni en la similitud, el ranking, el mix, el uso de
pilares/formatos o la regla de temas consecutivos. Sus renders viejos se siguen viendo en el panel. La
composición Remotion de reel sigue existiendo por si la usás a mano.

## Cargar métricas

En la ficha de cada pieza publicada o programada: likes, comentarios, guardados, compartidos,
alcance y consultas (a mano, desde Instagram) y su **tema**. Sirven para el ranking por
pilar/formato/objetivo. La estrategia **no concluye nada antes de ~8 semanas** de datos: hasta
entonces el mix es todo explorar.

## Ideas semanales y estrategia

- Cada **lunes 08:00** Haiku propone `MARKETING_IDEAS_POR_SEMANA` (5) ideas que van al banco
  (`estado=idea`, `semana=banco`) con su «Por qué:» en el texto, y avisa por Telegram.
  También se puede disparar a mano desde Contenido → Estrategia.
- Con datos suficientes el mix es ~70 % explotar / ~30 % explorar (5 → 3 y 2) y **se aplica en el
  código**: una idea es *explotar* si su pilar o su formato está en la mitad mejor del ranking
  (promedio de puntaje), si no *explorar*, y `filtrar_ideas` acepta como mucho `mix(n)` de cada
  grupo. Antes de ~8 semanas de datos no hay tope (mix equilibrado).
- Se descartan las ideas casi iguales a algo ya existente (similitud ≥ 0,75) y las que harían
  más de 2 piezas seguidas con el mismo tema.

## Crítico automático (2026-12)

Antes de la voz y el render, Haiku revisa el guion como director creativo (`critico.py`): puntúa de 1 a 5
gancho, claridad, interés para el público, naturalidad, valor comercial, originalidad, coherencia, CTA,
marca, formato y **dirección visual** (en reels: concepto, variedad de escenas, poco texto en pantalla).
Reglas visuales gratis se suman antes (reel sin `concepto`, la misma escena más de 2 veces o dos iguales
seguidas, poca variedad) y bajan la dirección visual a 2.

- Veredicto determinístico: **aprobado** (promedio ≥ 4 y ninguna dimensión ≤ 2), **necesita mejoras** o
  **requiere tu revisión** (un riesgo que no se arregla reescribiendo, como nombrar un cliente real).
- Con *necesita mejoras*, Sonnet reescribe con los cambios pedidos, como mucho `MARKETING_CRITICO_RONDAS`
  (2) veces. Si una reescritura no valida o se repite, queda la versión anterior.
- La pieza se renderiza igual con cualquier veredicto: **el crítico no reemplaza tu aprobación**. En
  *Aprobar* ves el puntaje, el veredicto y los problemas.
- Costo: ~USD 0,006 por revisión (tope `MARKETING_CRITICO_TOPE_MENSUAL_USD`, 0,5) + cada reescritura es un
  guion de Sonnet (cuenta en `MARKETING_TOPE_MENSUAL_USD`). Sin presupuesto se saltea. `MARKETING_CRITICO_ACTIVO=false` lo apaga.

## Guion repetido y seguridad del render

- Tras validar el guion se compara su texto visible (título de portada + título de la primera
  placa + tema de la pieza) con las demás piezas (misma similitud, ≥ 0,75): si se repite, el render
  queda `fallido` («Guion repetido… pieza X»), con aviso, sin tocar la pieza. Al **Rehacer**, la
  próxima versión recibe como feedback «Repetía «<idea>»…».
- El render service solo acepta `destino` = `marketing/<pieza>/<version>` (400 si no).
- Generar: un doble click no encola dos veces (`cache.add` de 30 s por pieza).

## Costos

Todo gasto pasa por `core.costs`: guiones de Sonnet (concepto `marketing_guion`, con tope mensual
`MARKETING_TOPE_MENSUAL_USD`, 3 por defecto) e ideas de Haiku (`marketing_ideas`). Contenido
muestra el gasto del mes contra el tope. El render no cuesta API.

## Radar de competencia (2026-12)

Cada **domingo 21:10** (`RADAR_ACTIVO=true`) Jarvis lee con Apify los últimos 12 posts de las cuentas de
**Admin → Cuentas de referencia** (vienen cargadas 8 de la competencia directa; se prenden, apagan o
agregan ahí o con `manage.py radar --agregar @usuario`), marca los posts que rinden el doble o más de la
mediana de su propia cuenta y Sonnet escribe un **brief** (qué funcionó afuera, huecos, tu semana e ideas
para probar). Llega por Telegram, queda en **Briefs semanales** y la tanda de ideas del lunes lo recibe
como `brief_mercado`.

### Inteligencia de contenido (2026-12)

- **Rendimiento relativo** (`radar.marcar_outliers`): cada post se compara con la mediana de los *otros*
  posts de su cuenta con la **misma métrica** (vistas en reels con vistas, interacción en el resto; nunca se
  mezclan ni se toma un dato faltante como cero). Guarda factor, métrica, mediana, muestra, **confianza**
  (alta/media/baja según la muestra, la antigüedad y si oculta likes) y el **motivo**. Un post de menos de
  48 h no es outlier todavía. `radar.candidatos(n)` arma el ranking (factor × confianza, máx. 2 por cuenta).
- **Desarme** (`analisis.py`): los mejores `RADAR_ANALISIS_POR_SEMANA` (6) candidatos sin analizar pasan por
  Haiku con su caption y su **portada** (bajada solo del CDN de Instagram, ≤ 3 MB, verificada y achicada):
  tipo de gancho, estructura, intención, CTA, formato visual, recursos, estilo visual, por qué pudo funcionar
  y cómo adaptarlo al estudio. Un post se analiza una vez (2 intentos si la respuesta es inválida). Tope
  propio `RADAR_ANALISIS_TOPE_MENSUAL_USD` (0,5; ~USD 0,01 por post).
- **Patrones** (`analisis.patrones`, sin IA): lo que se repite en los análisis de 60 días, con cuántos posts y
  **cuántas cuentas** lo respaldan. Uno de una sola cuenta se muestra como tal, nunca como tendencia.
- Adónde va: al brief (`inteligencia`), a las ideas del lunes (`patrones_mercado`, y el `por_que` cita la
  evidencia), al guion de cada pieza (`referencias_de_estilo`: patrones visuales y notas de portadas, como
  inspiración abstracta) y al panel (*Marketing → Radar*: cada post con su análisis y la lista de patrones).
- Cuentas: además de *competencia* y *referente*, el tipo puede ser *negocios* o *marketing* (otros rubros
  con formatos transferibles).

- Costo: un perfil de Apify por cuenta (~USD 0,003; 8 cuentas ≈ USD 0,10 por mes, dentro del tope de
  Apify que comparte con la prospección) + un brief de Sonnet por semana con tope propio
  `RADAR_TOPE_MENSUAL_USD` (1).
- A mano: `docker compose run --rm web python manage.py radar` (o `--solo-leer`, sin Sonnet).

## Métricas automáticas de Instagram (2026-12)

Cada día a las **05:10** Jarvis trae las publicaciones de los últimos `INSTAGRAM_METRICAS_DIAS` (90) días
con la API de Instagram (alcance, guardados, compartidos, vistas, likes, comentarios y, en reels, tiempo
medio de visualización) a **Publicaciones de Instagram**, y las copia a la pieza que corresponde: por el
link de la pieza o, si ese día hay una sola pieza publicada/programada sin link, por la fecha (y le
completa el link). `consultas` sigue siendo a mano. Sin costo de API.

Puesta en marcha (una vez):

1. El Instagram del estudio tiene que ser **cuenta profesional** (empresa o creador).
2. Hecho el 2026-12-05: app de Meta **Ulisao Estudio Baretta** (caso de uso "Administrar mensajes y
   contenido en Instagram") en el portfolio comercial **Estudio Baretta**, con la configuración de
   *login unificado* (más `instagram_manage_insights`) y @estudiobaretta como evaluador de Instagram.
   Desde 2026 Meta ya no ofrece *API setup with Instagram business login* en apps nuevas.
3. Token: Casos de uso → API de Instagram → *API setup with Unified login* → **Generar tokens de
   acceso** → **Generate token** junto a la cuenta. Se muestra **una sola vez**: copiarlo directo.
4. En `.env` del servidor: `INSTAGRAM_ACCESS_TOKEN=<token>` (y `INSTAGRAM_LOGIN=unificado`, el
   default); reiniciar `worker` y `beat`. O directo:
   `docker compose run --rm web python manage.py metricas_ig --token <token>` (lo guarda cifrado y
   sincroniza en el momento).
5. El token del login unificado (usuario del sistema) **no vence**. Deja de andar si se quita la app
   de la cuenta o la cuenta cambia de portfolio: generar otro y repetir el paso 4. Con una app vieja
   (`INSTAGRAM_LOGIN=instagram`) el token dura 60 días y Jarvis lo renueva solo cada semana.

## Contenido completo (2026-12): guiones, piezas, videos y Drive

El lunes, después de las ideas (08:00), Jarvis sigue solo:

| Hora | Qué hace | Costo |
| --- | --- | --- |
| 08:20 | **Guiones de reels hablados** (`GUIONES_POR_SEMANA`, 2): gancho, tomas, cierre, texto en pantalla, plano y caption. Sonnet, con el brief del radar, tus métricas y las ideas de la semana. Llegan por Telegram y quedan en *Guiones de reels* del admin (marcá *grabado*). | ~USD 0,05 por semana; tope propio `GUIONES_TOPE_MENSUAL_USD` |
| 08:40 | **Piezas**: renderiza las `MARKETING_AUTOGENERAR` (2) ideas más nuevas del banco (carrusel/historia) que no tienen render. Quedan *listo* para que las apruebes en el panel. | Lo de siempre por pieza (Sonnet) |
| 10:00 | **Carpeta de Drive de la semana**: `Jarvis · Estudio Baretta/Semana AAAA-MM-DD/` con *1 · Brief del radar*, *2 · Ideas*, *3 · Guiones* (Google Docs), `Piezas/<id idea>/` (PNG + caption) y `Videos/`. Link por Telegram. Idempotente: se puede correr otra vez. | Gratis |
| cada 30 min | **Videos**: lo que subas (desde el celular) a `Jarvis · Estudio Baretta/Entrada` se baja, se le cortan los silencios, se pasa a 9:16 (1080×1920, con fondo de la marca si era horizontal), se normaliza el audio (−14 LUFS) y se le queman subtítulos con Instrument Sans. Vuelve a `Semana…/Videos/` como `<nombre>-editado.mp4` + `.srt` + caption sugerido (Haiku); el crudo pasa a `Entrada/procesados`. | Gratis (FFmpeg + faster-whisper en el servidor); caption ~USD 0,001 |

Las piezas usan el estilo de `DESIGN.md` (copia de `DESIGN.estudiobaretta.md`): fondo ink `#09090c`,
texto bone, espectro solo en el logo y las auroras, Instrument Sans + **Instrument Serif itálica** para
una palabra de énfasis (`*palabra*` en el guion) + IBM Plex Mono en los rótulos.

A mano (sin esperar al lunes):

```bash
docker compose run --rm web python manage.py guiones_reels [--cantidad 3]
docker compose run --rm web python manage.py editar_video media/crudo.mp4 [--sin-subtitulos]
docker compose run --rm web python manage.py entrega_drive [--videos]
docker compose run --rm web python manage.py simular_semana   # todo el domingo + lunes, en orden
```

Puesta en marcha de Drive (una vez): habilitar **Google Drive API** en el mismo proyecto de Google Cloud
del calendario, dejar la pantalla de consentimiento en *In production* (en *Testing* el permiso vence a
los 7 días), volver a correr `manage.py google_calendar_auth` (ahora pide también Drive) y poner
`DRIVE_ACTIVO=true` en `.env`. Whisper baja su modelo (`VIDEO_WHISPER_MODELO`, *small*, ~460 MB) la
primera vez a `~/.cache/jarvis/whisper` (volumen `modelos` en Docker).

## Equipo de marketing (2026-12): cuándo, qué formato y qué está explotando

**Domingo 21:10 · radar + virales.** Además de la competencia, el radar busca en los hashtags de
`TENDENCIAS_HASHTAGS` los reels y posts que más explotan (interacción por día desde que salieron) y
los **sonidos** que se repiten en esos reels. Todo va al brief (sección *VIRALES DEL NICHO*), a las
ideas del lunes y a los guiones de reels. Admin → *Tendencias*. Costo: Apify USD 0,0026 por resultado,
~USD 0,16 por semana con los defaults.

**Lunes 08:50 · plan de la semana.** `PLAN_FEED_POR_SEMANA` (4) publicaciones de feed, de las que
`PLAN_REELS_POR_SEMANA` (2) son reels hablados, y `PLAN_HISTORIAS_POR_SEMANA` (3) historias:

- Días y horas: puntaje por día y franja (`calendario.py`) con tus métricas (pesan doble), los posts
  de la competencia y un punto de partida (mediodía y 19 h en días hábiles; finde más flojo) que se
  diluye a medida que hay datos. La API de Instagram ya no da la actividad de seguidores por hora.
- Formato: los reels van a los mejores lugares (llegan a gente nueva); si tus reels rinden 1,3 veces
  más que el feed se suma uno, si rinden 0,7 o menos se resta. Las historias, a días sin feed.
- Cada lugar lleva su guion (reel) o la pieza del banco (carrusel/historia), con fecha y hora puestas.
  **Aprobar el render = programarla**: la publicación del día te la manda a esa hora.
- Los días que quedan sin nada son descanso, y el plan dice por qué.

Llega por Telegram, queda como *0 · Plan de la semana* en Drive y en Admin → *Plan de publicación*.
A las **09:00** de cada día te avisa qué toca hoy (con el gancho del reel y el sonido sugerido). Con las
métricas de las 05:10, lo que Instagram muestra publicado queda *publicado*; lo de feed sin publicar
de hace más de 2 días, *salteado*.

```bash
docker compose run --rm web python manage.py plan_semana             # rehace el plan (lo sugerido)
docker compose run --rm web python manage.py plan_semana --ver --horarios   # ver plan + tabla de horarios
docker compose run --rm web python manage.py tendencias               # buscar virales ya (gasta Apify)
```

## Aprobar lo de mañana (2026-12)

Panel → Marketing → **Aprobar** (`/panel/marketing/aprobar/`): por defecto muestra lo que sale **mañana**
(antes de las 6 de la mañana, lo de hoy), con todas las placas o el video, el caption editable y los botones
**Aprobar**, **Aprobar las N** y **Rechazar y rehacer** (pide otra versión en el momento, con tu comentario).
Aprobar programa la subida a Instagram a la hora del plan. El caption sale del guion (Sonnet lo escribe en los
carruseles); un carrusel o reel sin caption no se puede aprobar. El inicio muestra "Aprobar lo que sale mañana (N)".

## Piezas del plan siempre listas (2026-12)

`preparar.py` se asegura de que cada carrusel e historia del plan tenga su render listo para aprobar:
corre después del plan del lunes (toda la semana) y todos los días a las **13:00 y 18:00** (hoy, mañana y
pasado). Lugar sin pieza → toma una del banco o pide una idea de ese formato; pieza sin render → la genera;
render fallido → reintenta con el error como feedback, hasta `PREPARAR_INTENTOS_DIA` (3) veces por pieza y
por día. Lo que no pudo dejar listo aparece en los avisos del panel.

## Reels automáticos (2026-12)

Cada semana el plan tiene `PLAN_REELS_POR_SEMANA` (3) reels: `PLAN_REELS_ANIMADOS_POR_SEMANA` (2) los hace
Jarvis solos y el resto son **hablados** (los grabás vos el finde: los guiones llegan el **viernes** a las 10).

Reel animado: Sonnet escribe un guion de 25 a 45 s con escenas animadas (número que cuenta, tarjeta, barras,
comparación) y la `narracion` de cada escena; una voz gratis la locuta (`voz.py`), Whisper local saca
el tiempo de cada palabra, las escenas se ajustan a la voz y Remotion renderiza `reel.mp4` con subtítulos palabra por
palabra. Queda para aprobar como cualquier pieza y, aprobado, sube como reel a su hora.

- Costo: guion ~USD 0,05 (Sonnet); la voz es gratis.
- `VOZ_MOTOR=auto` (por defecto): Gemini TTS si hay `GEMINI_API_KEY` (clave gratis de AI Studio, sin
  tarjeta; la voz con más emoción, con el tono pedido en `VOZ_ESTILO`), si no o si falla, Piper.
- Subtítulos solo donde hacen falta: si el texto de una escena ya dice lo que dice la voz (≥ 70 % de
  las palabras con contenido, `VOZ_UMBRAL_SIN_SUBTITULOS`), esa escena va sin subtítulos
  (`audio.sin_subtitulos`).
- `VOZ_MOTOR=piper`: voz local de hombre (`es_MX-ald-medium`; la única argentina de Piper es de mujer),
  corre en el servidor; el modelo (~115 MB) se baja solo de Hugging Face la primera vez a `~/.cache/jarvis/piper` (volumen `modelos` en Docker).
- `VOZ_MOTOR=google`: Google Cloud TTS Chirp 3 HD (`GOOGLE_TTS_VOZ`, español latino, más natural).
  Gratis hasta 1 millón de caracteres por mes (un reel ≈ 500). Pide `GOOGLE_TTS_API_KEY` del proyecto
  de Google Cloud con "Cloud Text-to-Speech API" activada (Google exige facturación activa aunque no cobre).
- `VOZ_MOTOR=` vacío, o si la voz falla: el reel sale sin voz y con la narración como subtítulo (avisa
  en el panel).
- Un lugar de reel hablado sin guion lo completa Jarvis con un reel animado.

## Personaje de Ulises (2026-12)

Escena `presentador` (solo reels): la ilustración de Ulises (`remotion/public/personaje/`) aparece abajo,
respira y mueve la boca al ritmo de la voz (dos bocas dibujadas que se superponen según los tiempos de
`audio.palabras`, `src/marca/boca.ts`); arriba va un cartel con `texto`. Sonnet la usa en el gancho y/o
antes del cierre, como mucho 2 por reel. Las bocas se regeneran con `python scripts/personaje_bocas.py`.

## TikTok en modo borrador (2026-12)

`tiktok.py`: los reels (video) y carruseles/posts (fotos) aprobados van como **borrador** a la bandeja de
TikTok a la misma hora que Instagram (beat cada 5 min, `TIKTOK_ACTIVO=true`). A Ulises le llega la
notificación de TikTok y toca Publicar. Las historias no van. La cuenta se conecta desde Marketing →
"Conectar TikTok" (tokens cifrados en `CredencialTikTok`, se renuevan solos). Los videos no llevan caption
por API: va en el aviso y en la tarjeta de TikTok para pegarla. Las fotos las baja TikTok de `/ig/m/<firma>`,
así que el dominio de `PUBLIC_BASE_URL` tiene que estar verificado en la app de TikTok.
