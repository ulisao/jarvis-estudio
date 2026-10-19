// Fase 7.F1: composición por tema, reparto de fotos y campos nuevos. `npm test` (node --test).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { validateContent } from "../lib/content.mjs";
import { ORDEN_TEMA, SECCIONES, repartirFotos } from "../lib/composicion.mjs";
import { DISENO_ENUMS, TEMAS, TEMA_FORMAS } from "../lib/diseno.mjs";
import { buildView } from "../lib/view.mjs";

const ejemplo = () => JSON.parse(readFileSync("content.example.json", "utf8"));
const fotos = (n) => Array.from({ length: n }, (_, i) => ({ src: `/fotos/ig/${i}.webp`, alt: `Foto ${i}` }));

/** Café real típico: sin WhatsApp, sin dirección, sin horarios; con Instagram, frase y fotos propias. */
function cafe(tema, nFotos, extra = {}) {
  const c = ejemplo();
  c.nombre = "Café Racer";
  c.rubro = "Cafetería";
  c.whatsapp = "[COMPLETAR]";
  c.direccion = "[COMPLETAR]";
  c.horarios = [{ dias: "Lunes a viernes", horas: "[COMPLETAR]" }];
  c.resenas = [];
  c.instagram = "cafe.racer";
  c.textos = { ...c.textos, frase: "Una buena taza no se apura.", cta_titulo: "¿Pasás a tomar algo?" };
  c.diseno = { tema };
  c.galeria = fotos(nFotos);
  if (nFotos === 0) delete c.galeria;
  return buildView({ ...c, ...extra });
}

/** Todas las fotos que se ven en la página (hero, banda, nosotros, servicios, galería). */
function visibles(v) {
  const l = [v.heroImg];
  if (v.orden.includes("banda")) l.push(v.fotos.banda);
  if (v.orden.includes("nosotros") && v.fotos.nosotros) l.push(v.fotos.nosotros);
  for (const s of v.servicios) if (s.foto) l.push(s.foto);
  if (v.orden.includes("galeria")) l.push(...v.galeria);
  return l.map((f) => f.src);
}

test("cada tema tiene su orden, solo con secciones conocidas y sin repetir", () => {
  assert.deepEqual(Object.keys(ORDEN_TEMA).sort(), [...TEMAS].sort());
  for (const tema of TEMAS) {
    const o = ORDEN_TEMA[tema];
    assert.equal(new Set(o).size, o.length, tema);
    assert.ok(o.every((id) => SECCIONES.includes(id)), tema);
    assert.ok(o.includes("servicios") && o.includes("cta"), tema);
  }
});

test("dos temas no son la misma página repintada: órdenes (y variantes de servicios) distintos", () => {
  const huellas = TEMAS.map((t) => `${cafe(t, 9).orden.join(">")}|${cafe(t, 9).diseno.servicios}`);
  assert.equal(new Set(huellas).size, TEMAS.length, huellas.join("\n"));
  // las ideas centrales de la spec
  assert.deepEqual(cafe("editorial", 9).orden.slice(0, 4), ["manifiesto", "servicios", "banda", "nosotros"]);
  assert.equal(cafe("editorial", 9).diseno.servicios, "alternado");
  assert.equal(cafe("oscuro", 9).diseno.servicios, "tarjetas_foto");
  assert.ok(!cafe("oscuro", 9).orden.includes("manifiesto"));
  assert.equal(cafe("tipografico", 9).diseno.servicios, "lista");
  for (const t of TEMAS) assert.ok(DISENO_ENUMS.servicios.includes(TEMA_FORMAS[t].servicios));
});

test("el orden solo lleva secciones que existen", () => {
  const { frase: _f, cta_titulo: _t, ...textos } = ejemplo().textos;
  const v = cafe("editorial", 0, { textos, instagram: undefined });
  assert.ok(!v.orden.includes("manifiesto"), "sin frase no hay manifiesto");
  assert.ok(!v.orden.includes("cta"), "sin WhatsApp, Instagram ni dirección no hay CTA");
  assert.ok(!v.orden.includes("ubicacion"));
  assert.ok(v.orden.includes("servicios"));
});

test("repartirFotos: sin repetir, y degrada con 0/1/4/9 fotos", () => {
  const plan = { banda: true, nosotros: true, servicios: 4 };
  for (const n of [0, 1, 4, 9]) {
    const r = repartirFotos(fotos(n), plan);
    const usadas = [r.hero, r.banda, r.nosotros, ...r.servicios, ...r.galeria].filter(Boolean).map((f) => f.src);
    assert.equal(new Set(usadas).size, usadas.length, `n=${n} repite fotos`);
    assert.ok(usadas.length <= n);
  }
  let r = repartirFotos(fotos(0), plan);
  assert.equal(r.hero, null);
  assert.deepEqual([r.banda, r.nosotros, r.galeria.length], [null, null, 0]);
  r = repartirFotos(fotos(1), plan);
  assert.equal(r.hero.src, "/fotos/ig/0.webp");
  assert.deepEqual([r.banda, r.nosotros, r.servicios.filter(Boolean).length, r.galeria.length], [null, null, 0, 0]);
  r = repartirFotos(fotos(4), plan); // 3 sobrantes: banda, servicios 2 (parcial) y nosotros... según prioridad
  assert.ok(r.banda);
  r = repartirFotos(fotos(9), plan); // hero + banda + nosotros + 4 servicios + 2 galería
  assert.ok(r.banda && r.nosotros);
  assert.equal(r.servicios.filter(Boolean).length, 4);
  assert.equal(r.galeria.length, 2);
});

test("repartirFotos: tarjetas con foto son todo o nada; lo parcial solo en alternado/lista", () => {
  const p = fotos(4); // hero + 3
  const todo = repartirFotos(p, { servicios: 4, parcial: false });
  assert.equal(todo.servicios.filter(Boolean).length, 0);
  const parcial = repartirFotos(p, { servicios: 4, parcial: true });
  assert.equal(parcial.servicios.filter(Boolean).length, 3);
  assert.equal(repartirFotos(fotos(3), { servicios: 4, parcial: true }).servicios.filter(Boolean).length, 2);
  assert.equal(repartirFotos(fotos(2), { servicios: 4, parcial: true }).servicios.filter(Boolean).length, 0, "una sola foto no hace una lista");
});

test("buildView: ninguna foto se repite en la página, con 0/1/4/9 fotos propias y en los 6 temas", () => {
  for (const tema of TEMAS) {
    for (const n of [0, 1, 4, 9]) {
      const v = cafe(tema, n);
      const s = visibles(v);
      assert.equal(new Set(s).size, s.length, `${tema} n=${n}: ${s.join(", ")}`);
      assert.ok(v.heroImg.src, `${tema} n=${n}: sin hero`);
    }
  }
});

test("buildView: con 9 fotos todo recibe foto y la galería muestra las que sobran", () => {
  const v = cafe("editorial", 9);
  assert.ok(v.fotos.banda && v.fotos.nosotros);
  assert.equal(v.servicios.filter((s) => s.foto).length, v.servicios.length);
  assert.equal(v.galeria.length, 9 - 1 - 1 - 1 - v.servicios.length);
  assert.ok(v.orden.includes("galeria"));
});

test("buildView: pocas fotos degradan (servicios sin foto, sin galería de una sola foto)", () => {
  const v = cafe("oscuro", 4); // tarjetas_foto necesita 4 para 4 servicios: no alcanza, quedan tarjetas sin foto
  assert.equal(v.servicios.filter((s) => s.foto).length, 0);
  assert.ok(v.fotos.banda && v.fotos.nosotros);
  const solo = cafe("editorial", 1);
  assert.equal(solo.fotos.banda, null);
  assert.ok(!solo.orden.includes("banda") && !solo.orden.includes("galeria"));
  const v0 = cafe("editorial", 0); // stock del rubro (hero + galería de stock)
  assert.match(v0.heroImg.src, /^\/fotos\/cafe\/hero\.webp$/);
});

test("`galeria: []` explícito: solo el hero de stock, sin banda ni galería", () => {
  const v = cafe("calido", 0, { galeria: [] });
  assert.equal(v.galeria.length, 0);
  assert.equal(v.fotos.banda, null);
  assert.ok(v.heroImg.src.startsWith("/fotos/"));
});

test("Instagram como CTA: sin WhatsApp el botón principal y el CTA usan Instagram", () => {
  const v = cafe("color", 6);
  assert.equal(v.wa, null);
  assert.equal(v.igUrl, "https://instagram.com/cafe.racer");
  assert.ok(v.orden.includes("cta"));
  assert.equal(v.secciones.cta, true);
  assert.equal(v.textos.cta_titulo, "¿Pasás a tomar algo?");
});

test("sin dirección ni horarios no hay sección Ubicación (la ciudad sola va al CTA)", () => {
  const v = cafe("profesional", 6);
  assert.equal(v.secciones.ubicacion, false);
  assert.ok(!v.orden.includes("ubicacion"));
  assert.ok(v.localidad);
  const con = cafe("profesional", 6, { direccion: "Av. Colón 1234" });
  assert.ok(con.orden.includes("ubicacion") && con.mapaLink);
});

test("instagram inválido se ignora; sin él ni WhatsApp ni dirección no hay CTA", () => {
  for (const malo of ["con espacio", "a/b", "x".repeat(31), "@arroba", ""]) {
    const v = cafe("oscuro", 6, { instagram: malo });
    assert.equal(v.igUrl, null, malo);
    assert.equal(v.instagram, "", malo);
    assert.ok(!v.orden.includes("cta"), malo);
  }
});

test("la frase se recorta a 160 caracteres y el modo limpio descarta [COMPLETAR]", () => {
  const larga = "a".repeat(300);
  const base = ejemplo();
  const v = buildView({ ...base, textos: { ...base.textos, frase: larga } });
  assert.equal(v.textos.frase.length, 160);
  const limpio = buildView({ ...base, textos: { ...base.textos, frase: "[COMPLETAR]", cta_titulo: "[COMPLETAR]" } });
  assert.equal(limpio.textos.frase, "");
  assert.equal(limpio.secciones.manifiesto, false);
  assert.equal(limpio.textos.cta_titulo, "Te esperamos");
});

test("overrides viejos (hero, servicios, tipografia, estilo) siguen mandando sobre el tema", () => {
  const c = ejemplo();
  c.diseno = { tema: "editorial", hero: "dividido", servicios: "tarjetas", tipografia: "industrial", estilo: "oscuro" };
  const v = buildView(c);
  assert.deepEqual([v.diseno.hero, v.diseno.servicios, v.diseno.tipografia, v.diseno.estilo], ["dividido", "tarjetas", "industrial", "oscuro"]);
  assert.equal(v.servicios.filter((s) => s.foto).length, 0, "tarjetas no lleva foto de servicio");
  assert.deepEqual(v.orden.filter((id) => ORDEN_TEMA.editorial.includes(id)), v.orden);
});

test("schema: campos nuevos (instagram, textos.frase, textos.cta_titulo) y variantes de servicios", () => {
  const c = ejemplo();
  c.instagram = "cafe.racer";
  c.textos.frase = "a".repeat(160);
  c.textos.cta_titulo = "¿Pasás a tomar algo?";
  c.diseno = { tema: "oscuro", servicios: "tarjetas_foto" };
  assert.equal(validateContent(c).ok, true);
  c.diseno = { servicios: "alternado" };
  assert.equal(validateContent(c).ok, true);
  for (const [campo, valor] of [
    ["instagram", "con espacio"],
    ["instagram", "@arroba"],
    ["instagram", "x".repeat(31)],
  ]) {
    const m = ejemplo();
    m[campo] = valor;
    assert.equal(validateContent(m).ok, false, valor);
  }
  const larga = ejemplo();
  larga.textos.frase = "a".repeat(161);
  assert.equal(validateContent(larga).ok, false);
  const schema = JSON.parse(readFileSync("schema.json", "utf8"));
  assert.deepEqual(schema.properties.diseno.properties.servicios.enum, DISENO_ENUMS.servicios);
});

test("content.example.json usa los campos nuevos y valida", () => {
  const c = ejemplo();
  assert.ok(c.instagram && c.textos.frase && c.textos.cta_titulo);
  assert.equal(validateContent(c).ok, true);
});

test("componentes: page.js recorre v.orden y existen Manifiesto, Banda y Cta", () => {
  const page = readFileSync("app/page.js", "utf8");
  assert.match(page, /v\.orden\.map/);
  for (const f of ["Manifiesto", "Banda", "Cta"]) assert.match(readFileSync(`app/components/${f}.js`, "utf8"), /export default function/);
});
