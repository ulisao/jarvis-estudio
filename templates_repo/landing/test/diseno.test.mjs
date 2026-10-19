// Variantes de diseño, alias de rubro, fotos por defecto y galería. `npm test` (node --test).
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import path from "node:path";
import { validateContent } from "../lib/content.mjs";
import {
  DISENO_ENUMS,
  RUBROS,
  fotosDeRubro,
  resolveDiseno,
  resolveGaleria,
  resolveRubro,
} from "../lib/diseno.mjs";
import { buildView, ensureContrast, contrastRatio } from "../lib/view.mjs";

const ejemplo = () => JSON.parse(readFileSync("content.example.json", "utf8"));

test("alias de rubro: panadería y similares caen en gastronomía", () => {
  for (const r of ["Panadería y confitería", "PANADERIA", "Pastelería", "Restaurante", "Café de especialidad", "Rotisería"]) {
    assert.equal(resolveRubro(r), "gastronomia", r);
  }
});

test("alias de rubro: los 8 rubros del seed", () => {
  const casos = {
    "Tienda de ropa": "ropa",
    "Indumentaria femenina": "ropa",
    "Ferretería": "ferreteria",
    "Corralón de materiales": "ferreteria",
    "Peluquería": "estetica",
    "Centro de estética": "estetica",
    "Veterinaria": "veterinaria",
    "Forrajería y mascotas": "veterinaria",
    "Inmobiliaria": "inmobiliaria",
    "Gimnasio": "gimnasio",
    "Gym funcional": "gimnasio",
    "Taller mecánico": "taller",
    "Gomería": "taller",
  };
  for (const [entrada, esperado] of Object.entries(casos)) assert.equal(resolveRubro(entrada), esperado, entrada);
});

test("alias de rubro: desconocido, vacío o [COMPLETAR] dan genérico", () => {
  for (const r of ["Estudio contable", "", undefined, null, "[COMPLETAR]"]) assert.equal(resolveRubro(r), "generico");
});

test("barbería no se confunde con bar", () => {
  assert.equal(resolveRubro("Barbería"), "estetica");
});

test("cada rubro tiene defaults válidos dentro de los enums", () => {
  for (const rubro of RUBROS) {
    const d = resolveDiseno(undefined, rubro);
    for (const k of ["tema", "hero", "servicios"]) {
      assert.ok(DISENO_ENUMS[k].includes(d[k]), `${rubro}.${k}=${d[k]}`);
    }
    assert.equal(d.tipografia, null, "tipografia y estilo solo son overrides");
    assert.equal(d.estilo, null);
  }
});

test("diseno parcial: lo que falta sale del default del rubro", () => {
  const base = resolveDiseno(undefined, "gimnasio");
  const d = resolveDiseno({ hero: "tipografico" }, "gimnasio");
  assert.equal(d.hero, "tipografico");
  assert.equal(d.servicios, base.servicios);
  assert.equal(d.tipografia, base.tipografia);
  assert.equal(d.estilo, base.estilo);
});

test("diseno con valores fuera del enum cae en el default (no rompe el build)", () => {
  const base = resolveDiseno(undefined, "ropa");
  assert.equal(resolveDiseno({ hero: "nope" }, "ropa").hero, base.hero);
});

test("fotos de stock: hero y galería existen en public/ para cada rubro", () => {
  for (const rubro of RUBROS) {
    const f = fotosDeRubro(rubro);
    assert.ok(f.galeria.length >= 3, rubro);
    for (const foto of [f.hero, ...f.galeria]) {
      assert.ok(existsSync(path.join("public", foto.src)), `${foto.src} no existe`);
      assert.ok(foto.alt.length > 3 || foto === f.hero);
    }
  }
});

test("galería: omitida usa fotos del rubro; vacía la oculta; propia tiene prioridad", () => {
  assert.ok(resolveGaleria(undefined, "taller").length >= 3);
  assert.deepEqual(resolveGaleria([], "taller"), []);
  const propia = [{ src: "/fotos/propia/a.webp", alt: "A" }];
  assert.deepEqual(resolveGaleria(propia, "taller"), propia);
});

test("buildView: content viejo (sin diseno ni galeria) se arma con defaults del rubro", () => {
  const v = buildView(ejemplo());
  assert.equal(v.rubroKey, "gastronomia");
  assert.ok(DISENO_ENUMS.hero.includes(v.diseno.hero));
  assert.ok(v.galeria.length >= 3);
  assert.ok(v.heroImg.src.startsWith("/fotos/gastronomia/"));
  assert.equal(v.diseno.tema, "calido");
  assert.equal(v.resenas.length, 1);
});

test("buildView: galería propia reemplaza la foto del hero", () => {
  const c = ejemplo();
  c.galeria = [{ src: "https://example.com/a.jpg", alt: "Local" }, { src: "/fotos/x/b.webp", alt: "Otra" }];
  const v = buildView(c);
  assert.equal(v.heroImg.src, "https://example.com/a.jpg");
  assert.equal(v.galeria.length, 2);
});

test("ensureContrast: el acento cumple AA sobre fondo claro y oscuro", () => {
  for (const c of ["#f2b134", "#777777", "#1f4e79", "#ff00aa"]) {
    assert.ok(contrastRatio(ensureContrast(c, "#ffffff"), "#ffffff") >= 4.5, `claro ${c}`);
    assert.ok(contrastRatio(ensureContrast(c, "#0f1115"), "#0f1115") >= 4.5, `oscuro ${c}`);
  }
});

test("schema: diseno y galeria son opcionales y validan enums", () => {
  const c = ejemplo();
  assert.equal(validateContent(c).ok, true);
  c.diseno = { hero: "foto", servicios: "grilla_iconos", tipografia: "calida", estilo: "oscuro" };
  assert.equal(validateContent(c).ok, true);
  c.diseno = { hero: "otro" };
  assert.equal(validateContent(c).ok, false);
  c.diseno = { colorcito: "x" };
  assert.equal(validateContent(c).ok, false);
  delete c.diseno;
  c.galeria = [{ src: "/fotos/a/b.webp", alt: "x" }, { src: "https://e.com/a.jpg", alt: "y" }];
  assert.equal(validateContent(c).ok, true);
  c.galeria = [{ src: "javascript:alert(1)", alt: "x" }];
  assert.equal(validateContent(c).ok, false);
  c.galeria = [{ src: "ftp://e.com/a.jpg", alt: "x" }];
  assert.equal(validateContent(c).ok, false);
  c.galeria = [];
  assert.equal(validateContent(c).ok, true);
});

test("los enums de schema.json coinciden con DISENO_ENUMS", () => {
  const schema = JSON.parse(readFileSync("schema.json", "utf8"));
  for (const [k, valores] of Object.entries(DISENO_ENUMS)) {
    assert.deepEqual(schema.properties.diseno.properties[k].enum, valores, k);
  }
});

test("todas las fuentes de public/fonts están declaradas en el CSS y cada tipografía tiene su bloque", () => {
  const css = readFileSync("app/globals.css", "utf8");
  for (const f of readdirSync("public/fonts").filter((n) => n.endsWith(".woff2"))) {
    assert.ok(css.includes(`/fonts/${f}`), `${f} no está en globals.css`);
  }
  for (const t of DISENO_ENUMS.tipografia.filter((x) => x !== "moderna")) {
    assert.ok(css.includes(`data-tipo="${t}"`), t);
  }
});

test("schema: estrellas opcional de 1 a 5 en reseñas", () => {
  const c = ejemplo();
  c.resenas = [{ texto: "Muy bueno", autor: "Ana", estrellas: 4 }];
  assert.equal(validateContent(c).ok, true);
  c.resenas[0].estrellas = 6;
  assert.equal(validateContent(c).ok, false);
});
