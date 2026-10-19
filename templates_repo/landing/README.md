# Plantilla landing (3.F1, rediseñada en 5.F1)

Landing de una página para comercios. Next.js 16 con `output: "export"`: el build deja
HTML/CSS estático en `out/`, listo para Cloudflare Pages. Sin librerías de UI ni de íconos;
fuentes y fotos auto-alojadas (nada de CDNs), para que ande bien en celulares.

Secciones (cada una es un componente en `app/components/`): barra superior fija, hero,
servicios, galería (si hay fotos), nosotros, reseñas (solo si hay), ubicación (embed de
Google Maps sin API key), pie y botón flotante de WhatsApp. Formato de `content.json`: ver
`../README.md` y `schema.json`.

## Uso

```bash
npm ci
cp /ruta/al/content.json .          # o: CONTENT_PATH=/ruta/content.json npm run build
npm run build                       # corre `npm run validate` antes (prebuild)
# resultado: out/  (subir out/ a Cloudflare Pages)
npm test                            # schema, variantes, alias de rubro, fotos (node --test)
npm run test:build                  # compila el ejemplo y una variante por hero (lento)
```

De dónde sale el contenido (lo usa `validate` y el build):

1. `CONTENT_PATH` si está definida.
2. `content.json` en esta carpeta (está en `.gitignore`: es del cliente).
3. Si no, `content.example.json` (comercio ficticio) con un **AVISO** en la consola.
   Sirve para desarrollo. La Fábrica (3.F4) siempre escribe `content.json` en `builds/`.

Si el contenido no cumple `schema.json`, `npm run build` falla antes de compilar y dice
qué campo está mal, por ejemplo:

```
ERROR: content.json no cumple schema.json:
  - (raíz): falta el campo obligatorio "rubro"
  - servicios: tiene que tener al menos 3 elementos
```

## Diseño: `diseno` (opcional)

Todo es opcional: un `content.json` sin `diseno` ni `galeria` sigue compilando y toma el tema
del rubro. **`tema` manda**: define tipografía, superficies y la forma de hero, servicios,
galería, nosotros, ubicación y footer (`<body data-tema>`). `hero`, `servicios`, `tipografia` y
`estilo` son overrides opcionales sobre el tema (contenido viejo sigue funcionando).

| `tema` | Cómo se ve | Tipografía | Hero · servicios |
| --- | --- | --- | --- |
| `oscuro` | Negro + acento (el secundario), títulos condensados en mayúsculas, mosaico de fotos | Anton + Barlow | foto · tarjetas |
| `editorial` | Crema, serif fina, hero centrado, carta con puntos y precios, fotos escalonadas | Cormorant Garamond + Inter | foto · lista |
| `calido` | Beige y madera, hero con foto en arco, fotos tipo polaroid, esquinas redondas | DM Serif Display + DM Sans | dividido · tarjetas |
| `color` | Bloques saturados (primario/secundario), bordes gruesos con sombra dura, cinta en movimiento | Bricolage Grotesque + DM Sans | tipografico (con foto) · grilla_iconos |
| `profesional` | Blanco + color institucional, hero dividido, tarjetas con ícono | Outfit + Inter | dividido · grilla_iconos |
| `tipografico` | Nombre gigante a todo el ancho, mucho aire, lista de servicios con líneas | Archivo Black + Inter | tipografico (con foto) · lista |

`colores.primario/secundario` siguen siendo el acento de marca en cada tema; el contraste AA
(4.5:1) de texto, texto suave y acento se garantiza sobre las superficies de todos los temas
(`SUPERFICIES_TEMA` en `lib/diseno.mjs`; el tema `color` deriva las suyas del secundario).

| Clave | Valores | Qué hace |
| --- | --- | --- |
| `tema` | `oscuro`, `editorial`, `calido`, `color`, `profesional`, `tipografico` | Ver tabla de arriba |
| `hero` | `foto`, `dividido`, `tipografico` | Override: foto a sangre · texto + foto · tipografía grande |
| `servicios` | `tarjetas`, `lista`, `grilla_iconos` | Override: tarjetas · filas numeradas · tarjetas con ícono SVG |
| `tipografia` | `moderna`, `clasica`, `calida`, `industrial` | Override del par: Outfit+Inter · Playfair+Source Sans 3 · DM Serif+DM Sans · Barlow Condensed+Barlow |
| `estilo` | `claro`, `oscuro`, `calido` | Override de superficies: blanco · casi negro · crema |

El rubro (`rubro` en `content.json`) se normaliza (sin tildes, minúsculas) y se mapea con una
tabla de alias (`lib/diseno.mjs`) a: `gastronomia`, `ropa`, `cosmetica`, `gimnasio`, `abogados`,
`inmobiliaria`, `arquitectura`, `tiendas`, `generico` (y las viejas `ferreteria`, `estetica`,
`veterinaria`, `taller`, para leads existentes). Lo desconocido cae en genérico. Tema por defecto:

| Rubro | tema |
| --- | --- |
| gastronomía, veterinaria | calido |
| ropa, cosmética, estética | editorial |
| gimnasio, taller | oscuro |
| abogados, inmobiliaria, ferretería, genérico | profesional |
| arquitectura | tipografico |
| tiendas | color |

## Fotos

- `public/fotos/<juego>/`: `hero.webp` (1600x900) y `1.webp`…`6.webp` (1200x900) de stock
  (Pexels License, uso comercial libre; autores en `public/fotos/CREDITOS.md`).
  Hero y galería las usan cuando el `content.json` no trae fotos propias.
- El juego sale de `resolverJuegoDeFotos(rubroKey, rubro)` (`lib/diseno.mjs`): primero un sub-juego por el
  texto libre del rubro (gastronomía: `cafe`, `restaurante`, `hamburgueseria`, `pizzeria`, `panaderia`,
  `heladeria`, `bar`; tiendas: `bazar`, `suplementos`, `muebleria`, `regaleria`), si no el juego de la clave
  (`JUEGO_DE_FOTOS`: gastronomía sin sub-juego -> `restaurante`; tiendas sin sub-juego y desconocido ->
  `generico`). Solo cambia la foto: tema, íconos y demás siguen la clave del rubro.
- `galeria: [{src, alt}]` (hasta 8): `src` es `/fotos/...` (archivo dentro de `public/fotos/`)
  o una URL `https://`. Si se pasa, la primera foto también es la del hero.
  Omitida: fotos de stock del rubro. `[]`: sin galería.
- Las imágenes son `<img>` con `width`/`height`, `loading="lazy"` (el hero: `eager` +
  `fetchpriority="high"`) y `decoding="async"`. El export estático no optimiza imágenes: agregar
  fotos propias ya recortadas y en WebP (~1600 px de ancho el hero, ~800 px la galería).
- `resenas[].estrellas` (1 a 5, opcional; si falta se muestran 5) y `textos.galeria_titulo`.

## Comportamiento

- **Modo limpio**: `[COMPLETAR]` nunca se ve (ni en el cuerpo, ni en `<title>` ni en meta). El
  campo se omite y el bloque que queda vacío desaparece: sin WhatsApp no hay botón ni botón
  flotante, sin horarios no hay bloque de horarios, sin dirección no hay mapa (y sin ambos,
  no hay sección de ubicación), sin texto "sobre nosotros" no hay esa sección, servicios sin
  título se descartan. `npm run validate` sigue avisando qué campos quedaron sin completar.
- Colores: si el texto no llega a contraste AA (4.5:1) ni en blanco ni en negro, el fondo
  se oscurece un poco (`--primario`/`--secundario`). El color de acento para texto/íconos
  (`--acento`) se ajusta contra las superficies del estilo elegido.
- El mapa es un iframe con `loading="lazy"`: no pesa en la carga inicial.
- Fuentes WOFF2 latin con `font-display: swap` en `public/fonts/` (licencias en
  `public/fonts/LICENCIAS.md`); el par elegido se precarga.
- Para no mandar telemetría de Next: `NEXT_TELEMETRY_DISABLED=1` en el entorno del build.
- Los comandos van desde esta carpeta (o con `npm --prefix`): el código resuelve las rutas
  con `process.cwd()`.
