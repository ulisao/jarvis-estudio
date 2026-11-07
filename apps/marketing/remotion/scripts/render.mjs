// Validates guiones and renders them.
//   node scripts/render.mjs                      -> the three examples
//   node scripts/render.mjs path/to/guion.json   -> any guion (reel -> MP4, carrusel/historia -> PNGs)
import { mkdirSync, readFileSync } from "node:fs";
import { basename, join, resolve } from "node:path";
import { validarGuion } from "../src/guion/validar.mjs";
import { RAIZ, empaquetar, renderizarGuion } from "./renderizar.mjs";
const entradas = process.argv.slice(2);
const archivos = entradas.length
  ? entradas.map((p) => resolve(p))
  : [
      join(RAIZ, "ejemplos", "reel-demo-whatsapp.json"),
      join(RAIZ, "ejemplos", "carrusel-senales-web.json"),
      join(RAIZ, "ejemplos", "historia-repetis-tareas.json"),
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
const serveUrl = await empaquetar();
const salida = join(RAIZ, "out");
mkdirSync(salida, { recursive: true });

for (const { nombre, guion } of guiones) {
  // Reels go to out/<nombre>/reel.mp4; carruseles and historias to out/<nombre>/NN.png.
  const carpeta = join(salida, nombre);
  console.log(`${guion.formato} ${nombre} -> ${carpeta}`);
  let ultimo = -1;
  const archivos = await renderizarGuion({
    guion,
    serveUrl,
    carpeta,
    onProgreso: (p) => {
      const pct = Math.floor(p * 10) * 10;
      if (pct !== ultimo) {
        ultimo = pct;
        console.log(`  ${pct}%`);
      }
    },
  });
  archivos.forEach((a) => console.log(`  ${join(carpeta, a)}`));
}
console.log("Listo.");
