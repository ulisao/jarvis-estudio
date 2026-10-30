import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { validarGuion } from "../src/guion/validar.mjs";
import { framesDelReel, limitesEscenas } from "../src/guion/duracion.mjs";
import { puntoOrbe } from "../src/marca/texto.ts";

const leer = (n) =>
  JSON.parse(readFileSync(new URL(`../ejemplos/${n}`, import.meta.url), "utf8"));
const clon = (o) => structuredClone(o);

const reel = () => leer("reel-demo-whatsapp.json");
const carrusel = () => leer("carrusel-senales-web.json");

function rechaza(guion, fragmento) {
  const r = validarGuion(guion);
  assert.equal(r.ok, false, "debería ser inválido");
  assert.ok(
    r.errores.some((e) => e.toLowerCase().includes(fragmento.toLowerCase())),
    `ningún error contiene "${fragmento}": ${JSON.stringify(r.errores)}`,
  );
}

test("el reel de ejemplo valida", () => {
  const r = validarGuion(reel());
  assert.deepEqual(r.errores, []);
  assert.equal(r.ok, true);
});

test("el carrusel de ejemplo valida", () => {
  const r = validarGuion(carrusel());
  assert.deepEqual(r.errores, []);
  assert.equal(r.ok, true);
});

test("rechaza un componente desconocido", () => {
  const g = reel();
  g.escenas[1].componente = "holograma";
  rechaza(g, "componente");
});

test("rechaza un texto que excede el máximo", () => {
  const g = reel();
  g.escenas[0].titulo = "x".repeat(33);
  rechaza(g, "máximo 32");
});

test("rechaza un asset fuera de assets/", () => {
  const g = reel();
  g.escenas[2].imagen = "../secreto.png";
  rechaza(g, "imagen");
});

test("rechaza un asset que no existe", () => {
  const g = reel();
  g.escenas[2].imagen = "assets/trabajos/no-existe.webp";
  rechaza(g, "no existe");
});

test("acepta grabacion.mp4 sin exigir el archivo", () => {
  const g = reel();
  g.escenas[3] = { componente: "captura", video: "grabacion.mp4", texto: "Demo", duracion_s: 6, subtitulo: "Demo" };
  assert.deepEqual(validarGuion(g).errores, []);
});

test("rechaza un reel de más de 30 s", () => {
  const g = reel();
  g.escenas[2].duracion_s = 12;
  g.escenas[3].duracion_s = 12;
  rechaza(g, "entre 15 y 30");
});

test("rechaza un reel de menos de 15 s", () => {
  const g = reel();
  g.escenas = g.escenas.slice(0, 2);
  rechaza(g, "entre 15 y 30");
});

test("rechaza un carrusel de 2 escenas", () => {
  const g = carrusel();
  g.escenas = g.escenas.slice(0, 2);
  rechaza(g, "entre 3 y 8");
});

test("rechaza un carrusel de 9 escenas", () => {
  const g = carrusel();
  while (g.escenas.length < 9) g.escenas.push(clon(g.escenas[1]));
  rechaza(g, "entre 3 y 8");
});

test("rechaza una placa con texto e items a la vez", () => {
  const g = carrusel();
  g.escenas[1].texto = "algo";
  rechaza(g, "exactamente uno");
});

test("rechaza una placa sin texto ni items", () => {
  const g = carrusel();
  delete g.escenas[1].items;
  rechaza(g, "exactamente uno");
});

test("rechaza una escena de reel sin subtitulo", () => {
  const g = reel();
  delete g.escenas[1].subtitulo;
  rechaza(g, "falta \"subtitulo\"");
});

test("rechaza una escena de reel sin duracion_s", () => {
  const g = reel();
  delete g.escenas[1].duracion_s;
  rechaza(g, "falta \"duracion_s\"");
});

test("rechaza duracion_s en una escena de carrusel", () => {
  const g = carrusel();
  g.escenas[1].duracion_s = 4;
  rechaza(g, "no admite \"duracion_s\"");
});

test("rechaza captura con imagen y video a la vez", () => {
  const g = reel();
  g.escenas[3].video = "assets/trabajos/humo-burger.webp";
  rechaza(g, "exactamente uno");
});

test("rechaza un zoom fuera de rango", () => {
  const g = reel();
  g.escenas[3].zoom.escala = 3;
  rechaza(g, "fuera de rango");
});

test("rechaza campos no previstos", () => {
  const g = reel();
  g.extra = true;
  rechaza(g, "campo no permitido");
});

test("rechaza assets/marca (los logos ya no se usan en el render)", () => {
  const g = reel();
  g.escenas[2].imagen = "assets/marca/logo-baretta.png";
  rechaza(g, "imagen");
});

test("punto orbe: solo reemplaza un punto final, nunca tras ? o !", () => {
  assert.deepEqual(puntoOrbe("Guardalo para después."), { texto: "Guardalo para después", orbe: true });
  assert.deepEqual(puntoOrbe("¿Qué te gustaría simplificar?"), { texto: "¿Qué te gustaría simplificar?", orbe: false });
  assert.deepEqual(puntoOrbe("¡Escribinos!"), { texto: "¡Escribinos!", orbe: false });
  assert.deepEqual(puntoOrbe("La misma pregunta"), { texto: "La misma pregunta", orbe: false });
  assert.deepEqual(puntoOrbe("Hola..."), { texto: "Hola..", orbe: true });
});

test("frames del reel = round(suma de duracion_s x 30)", () => {
  const g = reel();
  const suma = g.escenas.reduce((a, e) => a + e.duracion_s, 0);
  assert.equal(framesDelReel(g), Math.round(suma * 30));
  assert.equal(framesDelReel({ escenas: [{ duracion_s: 1.55 }, { duracion_s: 2.2 }] }), 113);
});

test("los límites de escena cubren el reel sin huecos", () => {
  const g = reel();
  const l = limitesEscenas(g);
  assert.equal(l[0].desde, 0);
  l.slice(1).forEach((x, i) => assert.equal(x.desde, l[i].desde + l[i].duracion));
  const ult = l.at(-1);
  assert.equal(ult.desde + ult.duracion, framesDelReel(g));
});
