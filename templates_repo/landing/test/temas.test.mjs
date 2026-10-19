// Fase 6.F1: seis temas, rubros nuevos y modo limpio. `npm test` (node --test).
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { validateContent } from "../lib/content.mjs";
import { DISENO_ENUMS, RUBROS, TEMAS, TEMA_POR_RUBRO, fotosDeRubro, resolveDiseno, resolveRubro } from "../lib/diseno.mjs";
import { buildView, contrastRatio } from "../lib/view.mjs";

const ejemplo = () => JSON.parse(readFileSync("content.example.json", "utf8"));
const ESPERADO = ["oscuro", "editorial", "calido", "color", "profesional", "tipografico"];
const PALETAS = [
  ["#8a4b14", "#f4c46a"],
  ["#1f4e79", "#f2b134"],
  ["#777777", "#888888"],
  ["#ff00aa", "#00ffee"],
  ["#000000", "#ffffff"],
  ["#ffffff", "#ffff00"],
  ["#0a7d3c", "#e2231a"],
];

test("el enum tema coincide entre diseno.mjs y schema.json", () => {
  const schema = JSON.parse(readFileSync("schema.json", "utf8"));
  assert.deepEqual([...TEMAS].sort(), [...ESPERADO].sort());
  assert.deepEqual(DISENO_ENUMS.tema, TEMAS);
  assert.deepEqual(schema.properties.diseno.properties.tema.enum, TEMAS);
});

test("schema: tema valida el enum y sigue conviviendo con los overrides", () => {
  const c = ejemplo();
  c.diseno = { tema: "oscuro", hero: "foto", tipografia: "clasica" };
  assert.equal(validateContent(c).ok, true);
  c.diseno = { tema: "neon" };
  assert.equal(validateContent(c).ok, false);
});

test("tema por defecto de cada rubro (COLA.md)", () => {
  const esperado = {
    gastronomia: "calido",
    ropa: "editorial",
    cosmetica: "editorial",
    gimnasio: "oscuro",
    abogados: "profesional",
    inmobiliaria: "profesional",
    arquitectura: "tipografico",
    tiendas: "color",
    generico: "profesional",
  };
  for (const [rubro, tema] of Object.entries(esperado)) {
    assert.equal(TEMA_POR_RUBRO[rubro], tema, rubro);
    assert.equal(resolveDiseno(undefined, rubro).tema, tema, rubro);
  }
  for (const rubro of RUBROS) assert.ok(TEMAS.includes(TEMA_POR_RUBRO[rubro]), `${rubro} sin tema válido`);
});

test("tema manda; hero/servicios/tipografia/estilo son overrides opcionales", () => {
  const d = resolveDiseno({ tema: "oscuro" }, "gastronomia");
  assert.equal(d.tema, "oscuro");
  assert.equal(d.tipografia, null);
  assert.equal(d.estilo, null);
  assert.ok(DISENO_ENUMS.hero.includes(d.hero));
  const o = resolveDiseno({ tema: "oscuro", hero: "dividido", servicios: "lista", tipografia: "clasica", estilo: "calido" }, "ropa");
  assert.deepEqual([o.hero, o.servicios, o.tipografia, o.estilo], ["dividido", "lista", "clasica", "calido"]);
  assert.equal(resolveDiseno({ tema: "nope" }, "abogados").tema, "profesional");
  assert.equal(resolveDiseno({ hero: "foto" }, "abogados").tema, "profesional");
});

test("alias de los rubros nuevos", () => {
  const casos = {
    "Cafetería": "gastronomia",
    "Estudio jurídico": "abogados",
    "Estudio de abogados": "abogados",
    "Suplementos deportivos": "tiendas",
    "Bazar": "tiendas",
    "Mueblería": "tiendas",
    "Regalería": "tiendas",
    "Librería": "tiendas",
    "Juguetería": "tiendas",
    "Decoración": "tiendas",
    "Perfumería": "cosmetica",
    "Cosmética natural": "cosmetica",
    "Skincare": "cosmetica",
    "Estudio de arquitectura": "arquitectura",
    "Constructora": "arquitectura",
    "Interiorismo": "arquitectura",
    "Barbería": "estetica",
    "Peluquería": "estetica",
    "Ferretería": "ferreteria",
    "Corralón de materiales": "ferreteria",
    "Taller mecánico": "taller",
    "Veterinaria": "veterinaria",
    "Tienda de ropa": "ropa",
    "Gimnasio": "gimnasio",
    "Inmobiliaria": "inmobiliaria",
  };
  for (const [entrada, esperado] of Object.entries(casos)) assert.equal(resolveRubro(entrada), esperado, entrada);
  assert.equal(resolveRubro("Estudio contable"), "generico");
  assert.notEqual(resolveRubro("Barbería"), "gastronomia");
});

test("toda clave de rubro resuelve a un juego de fotos que existe en disco", () => {
  for (const rubro of RUBROS) {
    const f = fotosDeRubro(rubro);
    assert.ok(f.galeria.length >= 3, rubro);
    for (const foto of [f.hero, ...f.galeria]) {
      assert.ok(existsSync(path.join("public", foto.src)), `${rubro}: ${foto.src} no existe`);
    }
  }
});

test("las fuentes nuevas existen, están en el CSS y tienen licencia", () => {
  const css = readFileSync("app/globals.css", "utf8");
  const lic = readFileSync("public/fonts/LICENCIAS.md", "utf8");
  for (const f of ["cormorant-garamond", "anton", "bricolage-grotesque", "archivo-black"]) {
    assert.ok(existsSync(`public/fonts/${f}.woff2`), f);
    assert.ok(css.includes(`/fonts/${f}.woff2`), f);
  }
  for (const nombre of ["Cormorant Garamond", "Anton", "Bricolage Grotesque", "Archivo Black"]) assert.ok(lic.includes(nombre), nombre);
  for (const t of TEMAS) assert.ok(css.includes(`data-tema="${t}"`), `CSS sin bloque de ${t}`);
});

test("cada tema expone data-tema y contraste AA en todas sus superficies, con cualquier paleta", () => {
  for (const tema of TEMAS) {
    for (const [primario, secundario] of PALETAS) {
      const c = ejemplo();
      c.colores = { primario, secundario };
      c.diseno = { tema };
      const v = buildView(c);
      assert.equal(v.diseno.tema, tema);
      const s = v.superficie;
      const dnd = `${tema} ${primario}/${secundario}`;
      for (const fondo of [s.fondo, s.alt, s.tarjeta]) {
        assert.ok(contrastRatio(s.texto, fondo) >= 4.5, `texto ${dnd}`);
        assert.ok(contrastRatio(s.suave, fondo) >= 4.5, `texto suave ${dnd} sobre ${fondo}`);
        assert.ok(contrastRatio(v.css["--acento"], fondo) >= 4.5, `acento ${dnd} sobre ${fondo}`);
      }
      assert.ok(contrastRatio(v.css["--primario"], v.css["--sobre-primario"]) >= 4.5, `primario ${dnd}`);
      assert.ok(contrastRatio(v.css["--secundario"], v.css["--sobre-secundario"]) >= 4.5, `secundario ${dnd}`);
    }
  }
});

test("overrides de estilo también cumplen AA", () => {
  for (const estilo of DISENO_ENUMS.estilo) {
    for (const [primario, secundario] of PALETAS) {
      const c = ejemplo();
      c.colores = { primario, secundario };
      c.diseno = { tema: "color", estilo };
      const v = buildView(c);
      for (const fondo of [v.superficie.fondo, v.superficie.alt, v.superficie.tarjeta]) {
        assert.ok(contrastRatio(v.css["--acento"], fondo) >= 4.5, `${estilo} ${primario}`);
        assert.ok(contrastRatio(v.superficie.suave, fondo) >= 4.5, `${estilo} suave`);
      }
    }
  }
});

// ---------- Modo limpio ----------

const SIN_COMPLETAR = () => {
  const c = ejemplo();
  c.nombre = "[COMPLETAR]";
  c.rubro = "[COMPLETAR]";
  c.eslogan = "[COMPLETAR]";
  c.direccion = "[COMPLETAR]";
  c.localidad = "[COMPLETAR]";
  c.whatsapp = "[COMPLETAR]";
  c.horarios = [{ dias: "[COMPLETAR]", horas: "[COMPLETAR]" }];
  c.servicios = [
    { titulo: "Pan", descripcion: "[COMPLETAR]", precio: "[COMPLETAR]" },
    { titulo: "[COMPLETAR]", descripcion: "[COMPLETAR]" },
    { titulo: "Tortas", descripcion: "Por encargo" },
  ];
  c.colores = { primario: "[COMPLETAR]", secundario: "[COMPLETAR]" };
  c.textos = {
    hero_subtitulo: "[COMPLETAR]",
    cta: "[COMPLETAR]",
    sobre_nosotros: "[COMPLETAR]",
    servicios_titulo: "[COMPLETAR]",
    sobre_nosotros_titulo: "[COMPLETAR]",
    resenas_titulo: "[COMPLETAR]",
    ubicacion_titulo: "[COMPLETAR]",
    galeria_titulo: "[COMPLETAR]",
    whatsapp_mensaje: "[COMPLETAR]",
  };
  return c;
};

test("modo limpio: view sin [COMPLETAR] y con las secciones vacías apagadas, para ningún tema", () => {
  for (const tema of TEMAS) {
    const c = SIN_COMPLETAR();
    c.diseno = { tema };
    const v = buildView(c);
    assert.ok(!JSON.stringify(v).includes("[COMPLETAR]"), `view ${tema}`);
    assert.equal(v.wa, null, "sin whatsapp no hay botón");
    assert.equal(v.mapa, null, "sin dirección no hay mapa");
    assert.equal(v.mapaLink, null);
    assert.equal(v.horarios.length, 0);
    assert.equal(v.secciones.ubicacion, false);
    assert.equal(v.secciones.nosotros, false);
    assert.equal(v.secciones.servicios, true);
    assert.equal(v.ubicacionTexto, "");
    assert.equal(v.nombre, "");
  }
});

test("modo limpio: servicios incompletos se descartan y los completos quedan", () => {
  const v = buildView(SIN_COMPLETAR());
  assert.deepEqual(v.servicios.map((s) => s.titulo), ["Pan", "Tortas"]);
  assert.equal(v.servicios[0].descripcion, "");
  assert.equal(v.servicios[0].precio, undefined);
  assert.equal(v.textos.cta, "Escribinos por WhatsApp");
  assert.equal(v.textos.servicios_titulo, "Servicios");
});

test("modo limpio: horarios y dirección sueltos mantienen sus bloques", () => {
  const c = ejemplo();
  c.whatsapp = "[COMPLETAR]";
  c.horarios = [{ dias: "Lunes", horas: "[COMPLETAR]" }, { dias: "Martes", horas: "9 a 12" }];
  c.direccion = "[COMPLETAR]";
  const v = buildView(c);
  assert.deepEqual(v.horarios, [{ dias: "Martes", horas: "9 a 12" }]);
  assert.equal(v.mapa, null);
  assert.equal(v.ubicacionTexto, "Marcos Juárez, Córdoba");
  assert.equal(v.secciones.ubicacion, true);
  assert.equal(v.secciones.horarios, true);
});

test("modo limpio: título y meta de layout sin [COMPLETAR]", async () => {
  const { tituloMeta } = await import("../lib/view.mjs");
  const m = tituloMeta(buildView(SIN_COMPLETAR()));
  assert.ok(!m.title.includes("[COMPLETAR]") && !m.description.includes("[COMPLETAR]"));
  assert.ok(m.title.length > 0);
  const ok = tituloMeta(buildView(ejemplo()));
  assert.match(ok.title, /La Espiga/);
});

test("el CSS ya no estiliza .completar", () => {
  assert.ok(!readFileSync("app/globals.css", "utf8").includes(".completar"));
});
