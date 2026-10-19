// `npm test` (node --test). Corre con cwd = templates_repo/landing.
import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { findCompletar, resolveContentPath, validateContent } from "../lib/content.mjs";
import { accessiblePair, buildView, contrastRatio, mapsEmbedUrl, textOn, whatsappUrl } from "../lib/view.mjs";

const ejemplo = () => JSON.parse(readFileSync("content.example.json", "utf8"));

function writeTmp(obj) {
  const dir = mkdtempSync(path.join(tmpdir(), "landing-"));
  const file = path.join(dir, "content.json");
  writeFileSync(file, typeof obj === "string" ? obj : JSON.stringify(obj));
  return file;
}

function runValidate(contentPath) {
  return spawnSync(process.execPath, ["scripts/validate.mjs"], {
    env: { ...process.env, CONTENT_PATH: contentPath },
    encoding: "utf8",
  });
}

test("el ejemplo cumple el schema", () => {
  const r = validateContent(ejemplo());
  assert.deepEqual(r.errors, []);
  assert.equal(r.ok, true);
});

test("admite [COMPLETAR] en textos, whatsapp y colores", () => {
  const c = ejemplo();
  c.eslogan = "[COMPLETAR]";
  c.whatsapp = "[COMPLETAR]";
  c.direccion = "[COMPLETAR]";
  c.colores.primario = "[COMPLETAR]";
  c.servicios[0].descripcion = "[COMPLETAR]";
  c.horarios[0].horas = "[COMPLETAR]";
  assert.equal(validateContent(c).ok, true);
  assert.deepEqual(findCompletar(c).sort(), [
    "colores.primario",
    "direccion",
    "eslogan",
    "horarios.0.horas",
    "servicios.0.descripcion",
    "whatsapp",
  ]);
});

test("reseñas: opcionales, vacías ok, sin [COMPLETAR] y con autor", () => {
  const c = ejemplo();
  delete c.resenas;
  assert.equal(validateContent(c).ok, true);
  c.resenas = [];
  assert.equal(validateContent(c).ok, true);
  c.resenas = [{ texto: "[COMPLETAR]", autor: "Juan" }];
  assert.equal(validateContent(c).ok, false);
  c.resenas = [{ texto: "Muy bueno" }];
  const r = validateContent(c);
  assert.equal(r.ok, false);
  assert.match(r.errors.join("\n"), /resenas\.0: falta el campo obligatorio "autor"/);
});

test("servicios: entre 3 y 6", () => {
  const c = ejemplo();
  c.servicios = c.servicios.slice(0, 2);
  const r = validateContent(c);
  assert.equal(r.ok, false);
  assert.match(r.errors.join("\n"), /servicios: tiene que tener al menos 3 elementos/);
  c.servicios = Array.from({ length: 7 }, (_, i) => ({ titulo: `S${i}`, descripcion: "d" }));
  assert.equal(validateContent(c).ok, false);
});

test("rechaza faltantes, colores mal, whatsapp mal y campos desconocidos", () => {
  const c = ejemplo();
  delete c.nombre;
  c.colores.secundario = "rojo";
  c.whatsapp = "+54 9 3472 00-0000";
  c.telefno = "123";
  const msg = validateContent(c).errors.join("\n");
  assert.match(msg, /falta el campo obligatorio "nombre"/);
  assert.match(msg, /colores\.secundario: valor inválido/);
  assert.match(msg, /whatsapp: valor inválido/);
  assert.match(msg, /campo desconocido "telefno"/);
});

test("rechaza textos vacíos o solo espacios", () => {
  const c = ejemplo();
  c.rubro = "   ";
  assert.equal(validateContent(c).ok, false);
  c.rubro = "";
  assert.equal(validateContent(c).ok, false);
});

test("npm run validate: ok con el ejemplo, falla claro con uno inválido", () => {
  const ok = runValidate("content.example.json");
  assert.equal(ok.status, 0, ok.stderr);
  assert.match(ok.stdout, /OK: .*cumple schema\.json/);

  const c = ejemplo();
  c.servicios = [];
  const mal = runValidate(writeTmp(c));
  assert.equal(mal.status, 1);
  assert.match(mal.stderr, /ERROR: .*no cumple schema\.json/);
  assert.match(mal.stderr, /servicios: tiene que tener al menos 3 elementos/);

  const roto = runValidate(writeTmp("{ esto no es json"));
  assert.equal(roto.status, 1);
  assert.match(roto.stderr, /no es JSON válido/);

  const falta = runValidate(path.join(tmpdir(), "no-existe-landing", "content.json"));
  assert.equal(falta.status, 1);
  assert.match(falta.stderr, /No se encontró el archivo de contenido/);
});

test("resolución de content: CONTENT_PATH > content.json > ejemplo", () => {
  assert.equal(resolveContentPath({ CONTENT_PATH: "/x/c.json" }).file, path.resolve("/x/c.json"));
  const r = resolveContentPath({});
  assert.match(r.file, /content(\.example)?\.json$/);
  assert.equal(r.isExample, r.file.endsWith("content.example.json"));
});

test("links de WhatsApp y Maps", () => {
  assert.equal(whatsappUrl("5493472000000", "Hola, ¿qué tal?"), "https://wa.me/5493472000000?text=Hola%2C%20%C2%BFqu%C3%A9%20tal%3F");
  assert.equal(whatsappUrl("5493472000000", "[COMPLETAR]"), "https://wa.me/5493472000000");
  assert.equal(whatsappUrl("[COMPLETAR]", "Hola"), null);
  assert.equal(
    mapsEmbedUrl("Av. Colón 1234", "Marcos Juárez, Córdoba"),
    "https://www.google.com/maps?q=Av.%20Col%C3%B3n%201234%2C%20Marcos%20Ju%C3%A1rez%2C%20C%C3%B3rdoba%2C%20Argentina&output=embed",
  );
  assert.equal(mapsEmbedUrl("[COMPLETAR]", "Marcos Juárez"), null);
});

test("colores: fallback si [COMPLETAR] y texto con contraste AA", () => {
  const c = ejemplo();
  c.colores = { primario: "[COMPLETAR]", secundario: "#ffff00" };
  const v = buildView(c);
  assert.equal(v.css["--primario"], "#1f4e79");
  assert.equal(v.css["--sobre-secundario"], "#111111");
  for (const bg of ["#000000", "#ffffff", "#8a4b14", "#f4c46a", "#777777", "#25d366", "#ff0000"]) {
    const { fondo, texto } = accessiblePair(bg);
    assert.ok(contrastRatio(fondo, texto) >= 4.5, bg);
  }
  assert.equal(accessiblePair("#8a4b14").fondo, "#8a4b14"); // si ya cumple, no se toca
  assert.equal(textOn("#000000"), "#ffffff");
});

test("vista: títulos por defecto y párrafos de sobre nosotros", () => {
  const c = ejemplo();
  delete c.textos.servicios_titulo;
  c.textos.sobre_nosotros = "Uno.\n\nDos.";
  const v = buildView(c);
  assert.equal(v.textos.servicios_titulo, "Servicios");
  assert.deepEqual(v.textos.parrafos, ["Uno.", "Dos."]);
  delete c.resenas;
  assert.deepEqual(buildView(c).resenas, []);
});
