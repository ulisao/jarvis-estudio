// `npm run test:build`: compila (next build) el ejemplo y un content.json por variante de hero, y revisa el HTML.
// Es lento (un build por caso), por eso no corre en `npm test`.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

const ejemplo = JSON.parse(readFileSync("content.example.json", "utf8"));

function build(contentPath) {
  const env = { ...process.env, NEXT_TELEMETRY_DISABLED: "1" };
  if (contentPath) env.CONTENT_PATH = contentPath;
  else delete env.CONTENT_PATH;
  const r = spawnSync("npm", ["run", "build"], { env, encoding: "utf8", shell: true });
  assert.equal(r.status, 0, `build falló:\n${r.stdout}\n${r.stderr}`);
  return readFileSync("out/index.html", "utf8");
}

function contenido(diseno, extra = {}) {
  const dir = mkdtempSync(path.join(tmpdir(), "landing-build-"));
  const file = path.join(dir, "content.json");
  const c = { ...ejemplo, ...extra };
  if (diseno) c.diseno = diseno;
  else delete c.diseno;
  for (const k of Object.keys(c)) if (c[k] === undefined) delete c[k];
  writeFileSync(file, JSON.stringify(c));
  return file;
}

let html = build(null);
assert.match(html, /hero--foto/);
assert.match(html, /servicios--iconos/);
assert.ok(existsSync("out/fotos/gastronomia/hero.webp"), "falta out/fotos/gastronomia/hero.webp");
assert.ok(existsSync("out/fonts/dm-sans.woff2"), "falta out/fonts");
console.log("OK ejemplo");

// content viejo: sin diseno ni galeria (rubro desconocido -> genérico)
html = build(contenido(null, { rubro: "Estudio contable", galeria: undefined }));
assert.match(html, /hero--dividido/);
assert.match(html, /src="\/fotos\/generico\/hero\.webp"/);
console.log("OK content sin diseno");

const combos = [
  ["foto", "tarjetas", "claro", "moderna"],
  ["dividido", "lista", "oscuro", "industrial"],
  ["tipografico", "grilla_iconos", "calido", "clasica"],
  ["foto", "grilla_iconos", "oscuro", "calida"],
];
for (const [hero, servicios, estilo, tipografia] of combos) {
  html = build(contenido({ hero, servicios, estilo, tipografia }));
  assert.match(html, new RegExp(`hero--${hero}`), hero);
  assert.match(html, new RegExp(`data-estilo="${estilo}"`), estilo);
  assert.match(html, new RegExp(`data-tipo="${tipografia}"`), tipografia);
  console.log(`OK ${hero}/${servicios}/${estilo}/${tipografia}`);
}

// sin galería, sin reseñas, sin whatsapp, sin dirección: la página igual compila
html = build(
  contenido({ hero: "tipografico" }, { galeria: [], resenas: [], whatsapp: "[COMPLETAR]", direccion: "[COMPLETAR]" }),
);
assert.ok(!html.includes('id="galeria"') && !html.includes('id="resenas"'));
assert.ok(!html.includes("<iframe"));
assert.match(html, /boton-inactivo/);
console.log("OK sin galería/reseñas/whatsapp/dirección");
