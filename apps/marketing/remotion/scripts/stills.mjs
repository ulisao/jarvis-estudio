// Extracts reel stills at given frames, for a quick visual check.
//   node scripts/stills.mjs ejemplos/reel-demo-whatsapp.json 40 150 300
import { mkdirSync, readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { renderStill, selectComposition } from "@remotion/renderer";
import { validarGuion } from "../src/guion/validar.mjs";

const RAIZ = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const [ruta, ...frames] = process.argv.slice(2);
if (!ruta || frames.length === 0) {
  console.error("Uso: node scripts/stills.mjs <guion.json> <frame> [<frame>...]");
  process.exit(1);
}
const guion = JSON.parse(readFileSync(resolve(ruta), "utf8"));
const r = validarGuion(guion);
if (!r.ok) {
  r.errores.forEach((e) => console.error(`  - ${e}`));
  process.exit(1);
}
const id = { reel: "Reel", carrusel: "Carrusel", historia: "Historia" }[guion.formato];
const serveUrl = await bundle({ entryPoint: join(RAIZ, "src", "index-render.ts"), publicDir: join(RAIZ, "public") });
const NAVEGADOR = process.env.REMOTION_BROWSER_EXECUTABLE || null;
const comp = await selectComposition({ serveUrl, id, inputProps: guion, browserExecutable: NAVEGADOR });
const carpeta = join(RAIZ, "out", "frames");
mkdirSync(carpeta, { recursive: true });
for (const f of frames) {
  const output = join(carpeta, `f-${f}.png`);
  await renderStill({ composition: comp, serveUrl, output, frame: Number(f), inputProps: guion, imageFormat: "png", browserExecutable: NAVEGADOR });
  console.log(output);
}
