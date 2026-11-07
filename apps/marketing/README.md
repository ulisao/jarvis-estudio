# Agente de marketing (Ulisao): cómo se usa

Genera piezas para el Instagram del estudio (**reel, carrusel e historia**), aprende de las
métricas que cargás a mano y propone ideas nuevas cada semana. **Nada se publica solo**: subís
las piezas aprobadas vos.

Todo está apagado por defecto (`MARKETING_ACTIVO=false`). El render (Remotion) y su estética
están en [`remotion/README.md`](remotion/README.md).

## Puesta en marcha (una vez, en el VPS)

1. Levantar el servicio de render: `docker compose up -d render` (red interna, sin puertos).
   Probar un render real en Oracle arm64 antes de confiar en él.
2. Cargar las 48 piezas ya producidas (los dos zips) como `programado`:
   `docker compose run --rm web python manage.py cargar_catalogo`. Es idempotente: se puede
   repetir y no pisa métricas ni estados.
3. En `.env`: `MARKETING_ACTIVO=true` (y, si hace falta, `MARKETING_TOPE_MENSUAL_USD`,
   `MARKETING_IDEAS_POR_SEMANA`, `MARKETING_RENDER_URL`). Reiniciar `web`, `worker` y `beat`.

## Generar y aprobar una pieza

1. Panel → **Contenido** → abrir una pieza en estado `idea` con formato reel, carrusel o historia.
2. **Generar**: Sonnet escribe el guion, se valida, se renderiza y la pieza pasa a `borrador`.
   Te llega un aviso por Telegram con el costo.
3. Revisá el video o las placas (las historias traen la sugerencia de sticker de cada placa y
   un `stickers.txt` en la descarga). Descargá el MP4 o el ZIP.
4. **Aprobar** si está bien, o **Rechazar** con un motivo: la pieza vuelve a `idea` y **Rehacer**
   le manda ese motivo a Sonnet como feedback.
5. Para un reel con captura real, subí antes una grabación de pantalla (mp4 o mov, ≤ 60 MB, ≤ 40 s)
   en la ficha; se guarda como `grabacion.mp4|mov` y el guion puede usarla.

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
