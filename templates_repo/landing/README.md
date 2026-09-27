# Plantilla landing (3.F1)

Landing de una página para comercios. Next.js 16 con `output: "export"`: el build deja
HTML/CSS estático en `out/`, listo para Cloudflare Pages. Sin librerías de UI, sin
imágenes y con fuentes del sistema, para que ande bien en celulares.

Secciones: hero, servicios, sobre nosotros, reseñas (solo si hay), ubicación (embed de
Google Maps sin API key) y botón flotante de WhatsApp. Formato de `content.json`: ver
`../README.md` y `schema.json`.

## Uso

```bash
npm ci
cp /ruta/al/content.json .          # o: CONTENT_PATH=/ruta/content.json npm run build
npm run build                       # corre `npm run validate` antes (prebuild)
# resultado: out/  (subir out/ a Cloudflare Pages)
npm test                            # tests de schema y helpers (node --test)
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

## Comportamiento

- `[COMPLETAR]` se muestra resaltado en amarillo. Sin WhatsApp no hay link (el botón
  queda gris) y sin dirección no hay mapa.
- Colores: si el texto no llega a contraste AA (4.5:1) ni en blanco ni en negro, el fondo
  se oscurece un poco. Así se mantiene la accesibilidad de Lighthouse con cualquier color.
- El mapa es un iframe con `loading="lazy"`: no pesa en la carga inicial.
- Para no mandar telemetría de Next: `NEXT_TELEMETRY_DISABLED=1` en el entorno del build.
- Los comandos van desde esta carpeta (o con `npm --prefix`): el código resuelve las rutas
  con `process.cwd()`.
