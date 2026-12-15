# Marketing: componentes de marca en Remotion (12.M1)

Prototipo de los componentes visuales del estudio (Remotion 4 + React + TypeScript)
y de los "guiones" JSON que los alimentan. Un guion produce **un reel** (MP4
1080x1920, 30 fps), **un carrusel** (PNG 1080x1350, uno por placa) **o una historia**
(1–4 PNG 1080x1920 con una sugerencia de sticker por pantalla en `stickers.txt`).

Proyecto Node independiente: no depende de Django ni de Docker.

## Requisitos

Node 22+ y npm. La primera vez que se renderiza Remotion descarga Chrome Headless
Shell (~120 MB).

```bash
cd apps/marketing/remotion
npm ci
```

## Previsualizar

```bash
npm run dev        # Remotion Studio (composiciones Reel y Carrusel, con los ejemplos)
```

En el Studio se puede editar el guion en el panel de props. En `Carrusel` el
**frame N es la placa N** (0-based): se mueve el cursor para recorrer las placas.

## Renderizar

```bash
npm run render:ejemplos                       # valida y renderiza los dos ejemplos
node scripts/render.mjs ruta/a/guion.json     # cualquier guion (reel -> MP4, carrusel/historia -> PNGs)
node scripts/stills.mjs ejemplos/reel-demo-whatsapp.json 45 300 590   # frames sueltos a out/frames/
```

Salida en `out/` (ignorado por git):

- `out/reel-demo-whatsapp/reel.mp4` (h264, yuv420p, 1080x1920)
- `out/carrusel-senales-web/01.png ... 06.png`
- `out/historia-repetis-tareas/01.png ... 03.png` + `stickers.txt`

El render **valida el guion antes de tocar Chrome**; si es inválido aborta y
lista los errores.

## Servicio de render (12.R1)

`server.mjs` (Node, sin framework) envuelve el mismo render para el worker de Django
(`apps/marketing/renderer.py`, `MARKETING_RENDER_URL`):

- `POST /render` `{guion, destino}` → valida el guion (400 `{errores}`), rechaza `destino`
  absoluto o con `..` (400), renderiza en `<MEDIA_ROOT>/<destino>/` y responde
  `200 {archivos: [rutas relativas a MEDIA_ROOT]}` (`reel.mp4`, o `01.png`…; la historia
  agrega `stickers.txt` al final). Una pieza a la vez; hasta 3 esperando, después `429`.
- `GET /healthz` → 200 cuando el bundle está listo (503 mientras arranca).
- El bundle (`src/index-render.ts`: Reel, Carrusel, Historia; el Studio usa `src/Root.tsx`) se
  arma una vez al arrancar. Variables: `MEDIA_ROOT` (`/media`), `PORT` (3000),
  `RENDER_COLA_MAX` (3), `RENDER_CONCURRENCY`.
- `Dockerfile`: Node 22 bookworm-slim + dependencias de Chromium + `remotion browser ensure`
  (chrome-headless-shell), usuario `node`, multi-arch (`docker buildx build --platform
  linux/amd64,linux/arm64 .`). En `docker-compose.yml` es el servicio `render` (red interna,
  sin puertos, `./media` compartido con web/worker, `mem_limit: 2g`).

## Tests


```bash
npm test             # node --test: guiones, duración, servidor y un render real (RENDER_SKIP=1 lo omite)
npm run typecheck    # tsc --noEmit
```

## El contrato: `guion.schema.json`

JSON Schema 2020-12, `additionalProperties: false` en todos lados. Campos en
español a propósito. Resumen:

```
{ version: 1, formato: "reel" | "carrusel", es_demo: boolean, escenas: [...] }
```

| componente | campos |
| --- | --- |
| `portada` | `etiqueta` (<=24), `titulo` (<=32), `contador?` ("01 / 03"), `texto?` (<=120) |
| `placa` | `titulo` (<=48) + exactamente uno de `texto` (<=160) o `items` (2-5, <=60 c/u) |
| `celular` | `imagen`, `texto` (<=80) |
| `captura` | exactamente uno de `imagen` o `video`; `zoom?` `{x, y, escala}` (x,y 0-1; escala 1-2.5); `texto` (<=80) |
| `cierre` | `cta?` (<=80; si falta se muestra `estudiobaretta.com.ar`) |

Solo en reels, en **todas** las escenas: `duracion_s` (1-12) y `subtitulo` (<=70).
Un carrusel **no** puede tenerlos.

Assets: `assets/trabajos/<archivo>.(webp|png|jpg|mp4)` (deben existir en
`public/`) o `grabacion.mp4|mov` (reservado para una tarea posterior; no se
chequea su existencia).

Reglas que el schema no expresa y aplica `validarGuion()`
(`src/guion/validar.mjs`, devuelve `{ ok, errores: string[] }`):

- reel: duración total entre 15 y 30 s; `duracion_s` y `subtitulo` obligatorios.
- carrusel: 3 a 8 escenas; sin `duracion_s` ni `subtitulo`.
- los assets referenciados existen en `public/`.

Duración del reel: `frames = round(sum(duracion_s) * 30)` (`src/guion/duracion.mjs`).
`es_demo: true` hace que `Celular` y `Captura` muestren el chip "demo".

## Componentes (`src/marca/`)

`Portada`, `Placa`, `Celular`, `Captura`, `Subtitulos`, `Cierre`, más `Fondo`
(lienzo + brillos), `Orbe` (punto y anillo), `Marco` (firma, fila de etiquetas) y
`tokens.ts` (colores, fuentes, brillos, orbe). El layout (`layout.ts`) respeta las
zonas seguras de Instagram en el reel (etiquetas en y=250, firma en y=1610,
subtítulos justo arriba de la firma) y re-proporciona todo para el carrusel.

## Fuentes y licencias

Geist y Geist Mono están vendorizadas en `public/fonts/` (woff2, subset latin) y se
cargan con `@remotion/fonts`; no hay pedidos a Google en el render. Licencia OFL en
`LICENCIAS.md`. Las capturas de `public/assets/trabajos/` se copiaron de
`sitio/img/trabajos/`. La marca (anillo orbe + "Baretta") se dibuja en código: los PNG
de logo no se usan en el render y no están en el repo.

## Reglas de contenido

- Capturas de trabajos de clientes solo con permiso del cliente, y nunca presentadas
  como demo de otra cosa (ej.: el panel de un local no puede mostrarse como si lo
  alimentara el asistente).
- Una demo se rotula como demo (`es_demo: true`) y solo muestra lo que la captura
  realmente muestra.
- No inventar clientes, casos ni métricas; no prometer resultados.

## Reels con voz y escenas animadas (2026-12)

Además de portada/placa/celular/captura/cierre, un **reel** puede usar escenas animadas estilo
"motion explainer": `numero` (cifra que cuenta, con `antes`/`despues` y `tono` pierde/gana), `frase`
(entra palabra por palabra, `*énfasis*` con el degradé), `tarjeta` (interfaz con encabezado, filas y una
píldora `destacado`), `barras` (crecen, la última con el degradé) y `comparacion` (dos columnas ✕/✓).
Son solo para reels.

Con voz, el guion trae `audio: {archivo: "voz-vN.mp3", palabras: [{w, t}]}` (el mp3 va en la carpeta
de la pieza, al lado de `grabacion.mp4`) y cada escena su `narracion`: el reel suena con esa voz y los
subtítulos siguen la narración palabra por palabra (no hace falta `subtitulo`). Duración total: 15 a 60 s.
Ejemplo: `ejemplos/reel-voz-turnos.json`.

## Motion design: escenas de producto, efectos y transiciones (2026-12)

Más escenas solo para reels (`src/marca/MotionUI.tsx`), elegidas por lo que la escena tiene que
**hacer** en la historia (el prompt del guion tiene la tabla):

| Escena | Qué muestra |
| --- | --- |
| `chat` | Una conversación de WhatsApp que se escribe sola: el negocio "escribe…" antes de contestar. `encabezado`, `arriba`, 2–6 `mensajes` `{de: cliente\|negocio, texto, hora}`. |
| `pasos` | 2–5 pasos que se encienden sobre un riel con el degradé. `automatico: true` cierra con la píldora "Todo automático". |
| `navegador` | Una web o sistema en una ventana que entra en perspectiva y escribe su `url`. Con `imagen` (captura real) hace scroll lento; sin imagen arma una interfaz (`titulo`, `filas`, `boton`) y un cursor le hace clic. |
| `lista` | Tareas que aparecen y después se tachan (`accion: tachar`, lo manual) o se tildan (`tildar`). |

- `frase` suma `efecto`: `palabras` (como antes), `mascara` (cada palabra sube detrás de una máscara)
  o `escala` (entra grande y desenfocada y se asienta), para el golpe del gancho.
- `transicion` por escena (solo reel): cómo **sale** la escena. `fundido` (por defecto), `deslizar`,
  `zoom` (empuja con desenfoque) o `barrido` (una línea del espectro barre la pantalla).
- `concepto` (solo reel): la dirección creativa en una frase. No se renderiza; se ve en *Aprobar*.
- Todo el movimiento sale de `MOVIMIENTO` en `src/marca/tokens.ts`: la curva firma de DESIGN.md
  (`cubic-bezier(0.19, 1, 0.22, 1)`) y pocas duraciones (entrada, escalón, salida, tipeo).

Ejemplo con todo: `ejemplos/reel-motion-consultas.json` (`node scripts/render.mjs` o `scripts/stills.mjs`).

Después de cada render el worker revisa los archivos (`apps/marketing/calidad.py`): tamaño de las placas,
y en el reel 1080×1920, 30 fps, duración del guion ±1,5 s y audio si tiene voz. Si algo falla el render
queda `fallido` con el motivo, nunca `listo` (`MARKETING_CONTROL_CALIDAD=false` lo apaga).
