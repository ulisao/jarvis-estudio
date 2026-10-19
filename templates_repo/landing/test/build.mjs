// `npm run test:build`: compila (next build) el ejemplo, cada uno de los 6 temas y los overrides, y revisa el HTML.
// Es lento (un build por caso), por eso no corre en `npm test`.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

import { TEMAS } from "../lib/diseno.mjs";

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
assert.match(html, /data-tema="calido"/);
assert.match(html, /hero--dividido/);
assert.match(html, /servicios--tarjetas/);
assert.match(html, /class="servicios servicios--tarjetas servicios--foto" data-n="4"/);
// 7.F1: el pool de 3 fotos se reparte (hero + nosotros + banda), sin repetir y sin galería
assert.match(html, /id="manifiesto"/);
assert.match(html, /id="banda"/);
assert.match(html, /nosotros--foto/);
assert.ok(!html.includes('id="galeria"'));
assert.match(html, /id="contacto"/);
assert.match(html, /https:\/\/instagram\.com\/laespiga/);
assert.ok(!html.includes("[COMPLETAR]"));
assert.ok(existsSync("out/fotos/panaderia/hero.webp"), "falta out/fotos/panaderia/hero.webp");
assert.ok(existsSync("out/fonts/dm-sans.woff2"), "falta out/fonts");
console.log("OK ejemplo");

// content viejo: sin diseno ni galeria (rubro desconocido -> genérico, tema profesional)
html = build(contenido(null, { rubro: "Estudio contable", galeria: undefined }));
assert.match(html, /data-tema="profesional"/);
assert.match(html, /hero--dividido/);
assert.match(html, /src="\/fotos\/generico\/hero\.webp"/);
console.log("OK content sin diseno");

// content de Fase 5 con overrides sueltos y sin tema: sigue funcionando (tema del rubro + overrides)
html = build(contenido({ hero: "tipografico", servicios: "lista", estilo: "oscuro", tipografia: "industrial" }));
assert.match(html, /data-tema="calido"/);
assert.match(html, /hero--tipografico/);
assert.match(html, /servicios--lista/);
assert.match(html, /data-estilo="oscuro"/);
assert.match(html, /data-tipo="industrial"/);
console.log("OK overrides sobre el tema del rubro");

// un build por tema, con campos [COMPLETAR]: modo limpio (ni en el cuerpo, ni en <title> ni en meta)
const FONTS_TEMA = {
  oscuro: "anton",
  editorial: "cormorant-garamond",
  calido: "dm-serif-display",
  color: "bricolage-grotesque",
  profesional: "outfit",
  tipografico: "archivo-black",
};
const ordenes = {};
const secciones = (h) => [...h.matchAll(/<(?:section|header) id="([a-z-]+)"/g)].map((m) => m[1]);
for (const tema of TEMAS) {
  html = build(
    contenido(
      { tema },
      {
        eslogan: "[COMPLETAR]",
        whatsapp: "[COMPLETAR]",
        direccion: "[COMPLETAR]",
        horarios: [{ dias: "Lunes a viernes", horas: "[COMPLETAR]" }],
        servicios: [
          ...ejemplo.servicios.slice(0, 3),
          { titulo: "[COMPLETAR]", descripcion: "[COMPLETAR]" },
        ],
        textos: { ...ejemplo.textos, hero_subtitulo: "[COMPLETAR]", whatsapp_mensaje: "[COMPLETAR]" },
      },
    ),
  );
  assert.match(html, new RegExp(`data-tema="${tema}"`), tema);
  assert.ok(!html.includes("[COMPLETAR]"), `${tema}: quedó [COMPLETAR] en el HTML`);
  assert.ok(!html.includes("completar"), `${tema}: quedó la marca .completar`);
  assert.ok(!html.includes("wa.me") && !html.includes("wa-flotante"), `${tema}: botón de WhatsApp sin número`);
  assert.ok(!html.includes("<iframe"), `${tema}: mapa sin dirección`);
  assert.ok(!html.includes("Horarios"), `${tema}: bloque de horarios sin horas`);
  assert.match(html, /<title>[^<]*La Espiga/);
  // 7.F1: sin WhatsApp ni dirección la página igual cierra con CTA de Instagram y footer con columnas
  assert.match(html, /id="contacto"/, `${tema}: sin CTA final`);
  assert.match(html, /Seguinos en Instagram/, `${tema}: sin botón de Instagram`);
  assert.match(html, /pie-col/, `${tema}: footer sin columnas`);
  assert.ok(!html.includes('id="ubicacion"'), `${tema}: Ubicación sin dirección ni horarios`);
  ordenes[tema] = secciones(html).join(">");
  assert.ok(existsSync(`out/fonts/${FONTS_TEMA[tema]}.woff2`), `${tema}: falta la fuente ${FONTS_TEMA[tema]}`);
  console.log(`OK tema ${tema}`);
}
assert.equal(new Set(Object.values(ordenes)).size, TEMAS.length, `dos temas con el mismo orden de secciones:
${JSON.stringify(ordenes, null, 1)}`);
console.log("OK órdenes distintos por tema");

// contenido completo (WhatsApp, dirección, horarios, 9 fotos): ubicación con mapa, todo con foto, sin repetir
{
  const unicas = Array.from({ length: 9 }, (_, i) => ({ src: `/fotos/ig/${String(i).padStart(2, "0")}.webp`, alt: `Foto ${i}` }));
  for (const tema of ["editorial", "tipografico"]) {
    html = build(contenido({ tema }, { galeria: unicas }));
    assert.match(html, /id="ubicacion"/);
    assert.match(html, /<iframe/);
    assert.match(html, /wa\.me/);
    assert.match(html, /Horarios/);
    assert.match(html, /id="galeria"/, `${tema}: con 9 fotos sobra galería`);
    const srcs = [...html.matchAll(/src="(\/fotos\/ig\/\d+\.webp)"/g)].map((m) => m[1]);
    assert.equal(new Set(srcs).size, srcs.length, `${tema}: foto repetida`);
    assert.equal(srcs.length, 9, `${tema}: las 9 fotos se reparten`);
    console.log(`OK completo ${tema}`);
  }
}

// sin galería, sin reseñas, sin whatsapp, sin dirección: la página igual compila
html = build(
  contenido({ tema: "tipografico" }, { galeria: [], resenas: [], whatsapp: "[COMPLETAR]", direccion: "[COMPLETAR]" }),
);
assert.ok(!html.includes('id="galeria"') && !html.includes('id="resenas"'));
assert.ok(!html.includes("<iframe"));
assert.ok(!html.includes("boton-inactivo"));
console.log("OK sin galería/reseñas/whatsapp/dirección");
