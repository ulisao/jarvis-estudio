// Variantes de diseño, alias de rubro, fotos por defecto y galería. `npm test` (node --test).
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import path from "node:path";
import { validateContent } from "../lib/content.mjs";
import {
  DISENO_ENUMS,
  JUEGO_DE_FOTOS,
  RUBROS,
  SUBJUEGOS,
  fotosDeRubro,
  fotosDelJuego,
  resolveDiseno,
  resolveGaleria,
  resolveRubro,
  resolverJuegoDeFotos,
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

/** Ancho y alto de un WebP (VP8 lossy, VP8L lossless o VP8X extendido) leyendo solo el encabezado. */
function dimsWebp(file) {
  const b = readFileSync(file);
  assert.equal(b.toString("ascii", 0, 4), "RIFF", `${file} no es RIFF`);
  assert.equal(b.toString("ascii", 8, 12), "WEBP", `${file} no es WebP`);
  const tipo = b.toString("ascii", 12, 16);
  if (tipo === "VP8 ") return { width: b.readUInt16LE(26) & 0x3fff, height: b.readUInt16LE(28) & 0x3fff };
  if (tipo === "VP8L") {
    const v = b.readUInt32LE(21);
    return { width: (v & 0x3fff) + 1, height: ((v >> 14) & 0x3fff) + 1 };
  }
  if (tipo === "VP8X") return { width: b.readUIntLE(24, 3) + 1, height: b.readUIntLE(27, 3) + 1 };
  throw new Error(`${file}: chunk WebP desconocido ${tipo}`);
}

// Cada foto pesa menos de 320 KB (la mayoría ronda 70-120 KB).
function revisarJuego(f, etiqueta, maxKB = 320) {
  assert.equal(f.galeria.length, 6, `${etiqueta}: cada juego es hero + 6`);
  const todas = [f.hero, ...f.galeria];
  for (const foto of todas) {
    const file = path.join("public", foto.src);
    assert.ok(existsSync(file), `${etiqueta}: ${foto.src} no existe`);
    assert.ok(statSync(file).size < maxKB * 1024, `${etiqueta}: ${foto.src} pesa más de ${maxKB} KB`);
    assert.deepEqual(dimsWebp(file), { width: foto.width, height: foto.height }, `${etiqueta}: ${foto.src} dimensiones`);
  }
  assert.deepEqual([f.hero.width, f.hero.height], [1600, 900]);
  for (const g of f.galeria) {
    assert.deepEqual([g.width, g.height], [1200, 900]);
    assert.ok(g.alt.length > 10, `${etiqueta}: alt corto en ${g.src}`);
  }
}

test("fotos de stock: cada clave de rubro resuelve a archivos existentes con las dimensiones correctas", () => {
  for (const rubro of RUBROS) revisarJuego(fotosDeRubro(rubro), rubro);
});

test("fotos de stock: cada sub-juego existe en disco con las dimensiones correctas", () => {
  assert.ok(SUBJUEGOS.length >= 11);
  for (const juego of SUBJUEGOS) revisarJuego(fotosDelJuego(juego), juego, 250);
});

test("fotos de stock: cada juego de la tabla JUEGO_DE_FOTOS existe y no hay carpetas huérfanas de más", () => {
  const usados = new Set([...Object.values(JUEGO_DE_FOTOS), ...SUBJUEGOS]);
  for (const j of usados) assert.ok(existsSync(path.join("public", "fotos", j, "hero.webp")), j);
  for (const d of readdirSync(path.join("public", "fotos"), { withFileTypes: true })) {
    if (d.isDirectory()) assert.ok(usados.has(d.name), `carpeta sin uso: fotos/${d.name}`);
  }
});

test("fotos de stock: cada juego tiene hero + 6 con alt, archivos únicos y sin repetir foto", () => {
  const juegos = readdirSync(path.join("public", "fotos"), { withFileTypes: true }).filter((d) => d.isDirectory());
  assert.ok(juegos.length >= 22);
  const vistos = new Set();
  for (const d of juegos) {
    const { hero, galeria } = fotosDelJuego(d.name);
    assert.equal(galeria.length, 6, `${d.name}: hero + 6`);
    assert.deepEqual(galeria.map((g) => g.src), [1, 2, 3, 4, 5, 6].map((n) => `/fotos/${d.name}/${n}.webp`));
    for (const f of [hero, ...galeria]) {
      assert.ok(existsSync(path.join("public", f.src)), `${f.src} no existe`);
      assert.ok(!vistos.has(f.src));
      vistos.add(f.src);
    }
    for (const g of galeria) assert.ok(g.alt.trim().length > 10, `${d.name}: alt de ${g.src}`);
    assert.equal(new Set(galeria.map((g) => g.alt)).size, 6, `${d.name}: alts repetidos`);
    const archivos = readdirSync(path.join("public", "fotos", d.name)).sort();
    assert.deepEqual(archivos, ["1.webp", "2.webp", "3.webp", "4.webp", "5.webp", "6.webp", "hero.webp"], `${d.name}: archivos sueltos`);
  }
});

test("sub-juego de fotos: el texto específico del rubro elige el juego", () => {
  const casos = {
    "Cafetería": "cafe",
    "Café de especialidad": "cafe",
    "Coffee shop": "cafe",
    "Hamburguesería": "hamburgueseria",
    "Burger bar": "hamburgueseria",
    "Pizzería": "pizzeria",
    "Panadería y confitería": "panaderia",
    "Pastelería": "panaderia",
    "Heladería": "heladeria",
    "Bar": "bar",
    "Cervecería artesanal": "bar",
    "Vinoteca": "bar",
    "Restaurante": "restaurante",
    "Parrilla": "restaurante",
    "Bodegón": "restaurante",
    "Rotisería": "restaurante",
    "Suplementos deportivos": "suplementos",
    "Mueblería": "muebleria",
    "Decoración": "muebleria",
    "Regalería": "regaleria",
    "Bazar": "bazar",
  };
  for (const [texto, juego] of Object.entries(casos)) {
    assert.equal(resolverJuegoDeFotos(resolveRubro(texto), texto), juego, texto);
  }
});

test("sub-juego de fotos: café no es panadería ni barbería es bar", () => {
  assert.notEqual(resolverJuegoDeFotos("gastronomia", "Café y panadería"), "panaderia");
  assert.equal(resolveRubro("Barbería"), "estetica");
  assert.equal(resolverJuegoDeFotos("estetica", "Barbería"), "estetica");
  assert.notEqual(resolverJuegoDeFotos(resolveRubro("Barbería clásica"), "Barbería clásica"), "bar");
});

test("sub-juego de fotos: la clave del rubro no cambia (tema, íconos)", () => {
  assert.equal(resolveRubro("Suplementos deportivos"), "tiendas");
  assert.equal(resolveRubro("Hamburguesería"), "gastronomia");
  assert.equal(resolveRubro("Cafetería"), "gastronomia");
  const v = buildView({ ...ejemplo(), rubro: "Suplementos deportivos", galeria: undefined, diseno: undefined });
  assert.equal(v.rubroKey, "tiendas");
  assert.equal(v.diseno.tema, "color");
  assert.ok(v.heroImg.src.startsWith("/fotos/suplementos/"));
  assert.ok(v.galeria.every((g) => g.src.startsWith("/fotos/suplementos/")));
});

test("sub-juego de fotos: no se cuela en rubros ajenos y los rubros nuevos usan su propio juego", () => {
  assert.equal(resolverJuegoDeFotos("gimnasio", "Gimnasio y suplementos"), "gimnasio");
  assert.equal(resolverJuegoDeFotos("arquitectura", "Arquitectura y deco"), "arquitectura");
  assert.equal(resolverJuegoDeFotos("cosmetica", "Cosmética"), "cosmetica");
  assert.equal(resolverJuegoDeFotos("abogados", "Estudio jurídico"), "abogados");
  assert.equal(resolverJuegoDeFotos("inmobiliaria", "Inmobiliaria"), "inmobiliaria");
  assert.equal(resolverJuegoDeFotos("ropa", "Tienda de ropa"), "ropa");
  assert.equal(resolverJuegoDeFotos("gastronomia", "Comida casera"), "restaurante");
  assert.equal(resolverJuegoDeFotos("tiendas", "Librería"), "generico");
});

test("sub-juego de fotos: desconocido, vacío o sin texto cae en genérico", () => {
  assert.equal(resolverJuegoDeFotos(resolveRubro("Estudio contable"), "Estudio contable"), "generico");
  assert.equal(resolverJuegoDeFotos("generico", ""), "generico");
  assert.equal(resolverJuegoDeFotos("generico", undefined), "generico");
  assert.equal(resolverJuegoDeFotos("generico", "[COMPLETAR]"), "generico");
  assert.equal(resolverJuegoDeFotos("no-existe", "algo"), "generico");
});

test("fotosDeRubro: sin texto usa el juego por defecto de la clave; con texto el sub-juego", () => {
  assert.ok(fotosDeRubro("gastronomia").hero.src.startsWith("/fotos/restaurante/"));
  assert.ok(fotosDeRubro("gastronomia", "Cafetería").hero.src.startsWith("/fotos/cafe/"));
  const cafe = fotosDeRubro("gastronomia", "Cafetería");
  assert.ok(cafe.galeria.every((g) => !/pan|baguette|panader/i.test(g.alt)), "alts de café sin panes");
  assert.ok(resolveGaleria(undefined, "tiendas", "Bazar")[0].src.startsWith("/fotos/bazar/"));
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
  assert.ok(v.fotos.banda && v.fotos.nosotros); // 7.F1: la galería es lo que sobra del reparto
  assert.ok(v.heroImg.src.startsWith("/fotos/panaderia/"));
  assert.equal(v.diseno.tema, "calido");
  assert.equal(v.resenas.length, 1);
});

test("buildView: galería propia reemplaza la foto del hero", () => {
  const c = ejemplo();
  c.galeria = [{ src: "https://example.com/a.jpg", alt: "Local" }, { src: "/fotos/x/b.webp", alt: "Otra" }];
  const v = buildView(c);
  assert.equal(v.heroImg.src, "https://example.com/a.jpg");
  assert.equal(v.fotos.nosotros.src, "/fotos/x/b.webp"); // el resto del pool va a las secciones (calido: nosotros)
  assert.equal(v.galeria.length, 0);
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

// 8.F1: ../fotos.json es la fuente única de rubro -> tema y rubro -> juego de fotos; apps/factory (Python) lo lee igual.
// Los mismos casos están en apps/factory/tests/test_landing_html.py (test_resolucion_igual_que_diseno_mjs).
test("fotos.json: rubro y juego de fotos resuelven igual que en Python", async () => {
  const { resolveRubro, resolverJuegoDeFotos } = await import("../lib/diseno.mjs");
  const casos = [
    ["Panadería y confitería", "gastronomia", "panaderia"],
    ["Cafetería", "gastronomia", "cafe"],
    ["Hamburguesería", "gastronomia", "hamburgueseria"],
    ["Heladería", "gastronomia", "heladeria"],
    ["Restaurante", "gastronomia", "restaurante"],
    ["Bar", "gastronomia", "bar"],
    ["Cervecería", "generico", "bar"],
    ["Veterinaria", "veterinaria", "veterinaria"],
    ["Peluquería", "estetica", "estetica"],
    ["Suplementos deportivos", "tiendas", "suplementos"],
    ["Mueblería", "tiendas", "muebleria"],
    ["Regalería", "tiendas", "regaleria"],
    ["Bazar", "tiendas", "bazar"],
    ["Ferretería", "ferreteria", "ferreteria"],
    ["Taller mecánico", "taller", "taller"],
    ["Estudio jurídico", "abogados", "abogados"],
    ["Gimnasio", "gimnasio", "gimnasio"],
    ["Algo raro", "generico", "generico"],
    ["", "generico", "generico"],
    ["[COMPLETAR]", "generico", "generico"],
  ];
  for (const [rubro, clave, juego] of casos) {
    assert.equal(resolveRubro(rubro), clave, rubro);
    assert.equal(resolverJuegoDeFotos(clave, rubro), juego, rubro);
  }
});
