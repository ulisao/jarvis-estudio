// Validates guiones and renders them.
//   node scripts/render.mjs                      -> both examples
//   node scripts/render.mjs path/to/guion.json   -> any guion (reel -> MP4, carrusel -> PNGs)
import { mkdirSync, readFileSync } from "node:fs";
import { basename, dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderMedia, renderStill, selectComposition } from "@remotion/renderer";
import { validarGuion } from "../src/guion/validar.mjs";

const RAIZ = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const entradas = process.argv.slice(2);
const archivos = entradas.length
  ? entradas.map((p) => resolve(p))
  : [
      join(RAIZ, "ejemplos", "reel-demo-whatsapp.json"),
      join(RAIZ, "ejemplos", "carrusel-senales-web.json"),
    ];

// 1. Validate everything before touching the renderer.
const guiones = archivos.map((ruta) => ({
  ruta,
  nombre: basename(ruta, ".json"),
  guion: JSON.parse(readFileSync(ruta, "utf8")),
}));
let invalido = false;
for (const g of guiones) {
  const r = validarGuion(g.guion);
  if (!r.ok) {
    invalido = true;
    console.error(`\nGuion inválido: ${g.ruta}`);
    r.errores.forEach((e) => console.error(`  - ${e}`));
  }
}
if (invalido) {
  console.error("\nRender abortado: corregí los guiones.");
  process.exit(1);
}

// 2. Bundle once, render each guion.
const serveUrl = await bundle({ entryPoint: join(RAIZ, "src", "index.ts"), publicDir: join(RAIZ, "public") });
const salida = join(RAIZ, "out");
mkdirSync(salida, { recursive: true });

for (const { nombre, guion } of guiones) {
  if (guion.formato === "reel") {
    const comp = await selectComposition({ serveUrl, id: "Reel", inputProps: guion });
    const destino = join(salida, `${nombre}.mp4`);
    console.log(`Reel ${nombre}: ${comp.durationInFrames} frames -> ${destino}`);
    let ultimo = -1;
    await renderMedia({
      composition: comp,
      serveUrl,
      codec: "h264",
      pixelFormat: "yuv420p",      crf: 18,
      outputLocation: destino,
      inputProps: guion,
      onProgress: ({ progress }) => {
        const pct = Math.floor(progress * 10) * 10;
        if (pct !== ultimo) {
          ultimo = pct;
          console.log(`  ${pct}%`);
        }
      },
    });
  } else {
    const comp = await selectComposition({ serveUrl, id: "Carrusel", inputProps: guion });
    const carpeta = join(salida, nombre);
    mkdirSync(carpeta, { recursive: true });
    for (let i = 0; i < guion.escenas.length; i++) {
      const destino = join(carpeta, `${String(i + 1).padStart(2, "0")}.png`);
      await renderStill({
        composition: comp,
        serveUrl,
        output: destino,
        frame: i,
        inputProps: guion,
        imageFormat: "png",
      });
      console.log(`Carrusel ${nombre}: ${destino}`);
    }
  }
}
console.log("Listo.");
