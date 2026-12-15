import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { grabacionesReferidas, validarGuion } from "../src/guion/validar.mjs";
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

test("rechaza un reel de más de 60 s", () => {
  const g = reel();
  for (const e of g.escenas) e.duracion_s = 12;
  rechaza(g, "entre 15 y 60");
});

test("rechaza un reel de menos de 15 s", () => {
  const g = reel();
  g.escenas = g.escenas.slice(0, 2);
  rechaza(g, "entre 15 y 60");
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

const historia = (n = 2) => ({
  version: 1,
  formato: "historia",
  es_demo: false,
  escenas: [
    { componente: "portada", etiqueta: "Estudio Baretta", titulo: "Una web simple", sticker: "Encuesta: ¿Tenés web?" },
    { componente: "placa", titulo: "Lo esencial", texto: "Un lugar claro." },
    { componente: "cierre", cta: "Escribinos." },
    { componente: "cierre" },
  ].slice(0, n),
});

test("historia de 1 a 4 escenas valida", () => {
  for (const n of [1, 2, 3, 4]) assert.deepEqual(validarGuion(historia(n)).errores, []);
});

test("historia rechaza 5 escenas, sticker largo, duracion_s y sticker en otros formatos", () => {
  const g = historia(4);
  g.escenas.push({ componente: "cierre" });
  rechaza(g, "historia: tiene 5 escenas");
  const s = historia(1);
  s.escenas[0].sticker = "x".repeat(121);
  rechaza(s, "texto demasiado largo");
  const d = historia(1);
  d.escenas[0].duracion_s = 5;
  rechaza(d, 'una historia no admite "duracion_s"');
  const c = carrusel();
  c.escenas[0].sticker = "Encuesta: x";
  rechaza(c, 'un carrusel no admite "sticker"');
});

test("grabacionesReferidas: lista las grabaciones de la pieza y nada más", () => {
  const g = reel();
  assert.deepEqual(grabacionesReferidas(g), []);
  g.escenas[3] = { componente: "captura", video: "grabacion.mov", texto: "Demo", duracion_s: 6, subtitulo: "Demo" };
  assert.deepEqual(grabacionesReferidas(g), ["grabacion.mov"]);
  assert.deepEqual(grabacionesReferidas(null), []);
});

test("rechaza rutas tipo grabacion que no son la reservada", () => {
  for (const ruta of ["../grabacion.mp4", "x/grabacion.mp4", "grabacion.avi", "media:marketing/1/grabacion.mp4"]) {
    const g = reel();
    g.escenas[3] = { componente: "captura", video: ruta, texto: "Demo", duracion_s: 6, subtitulo: "Demo" };
    assert.ok(!validarGuion(g).ok, ruta);
  }
});

test("reel con voz y escenas animadas (ejemplo) es válido", () => {
  const g = JSON.parse(readFileSync(new URL("../ejemplos/reel-voz-turnos.json", import.meta.url), "utf8"));
  assert.deepEqual(validarGuion(g).errores, []);
  delete g.audio;
  assert.deepEqual(validarGuion(g).errores, []); // con narración alcanza
  for (const e of g.escenas) delete e.narracion;
  assert.ok(validarGuion(g).errores.some((e) => e.includes('falta "subtitulo"')));
});

test("escenas animadas solo en reels", () => {
  const g = carrusel();
  g.escenas[1] = { componente: "frase", texto: "Hola" };
  rechaza(g, "solo para reels");
});

// --- motion design (2026-12): chat, pasos, navegador, lista, efectos y transiciones ---------------

const motion = () => leer("reel-motion-consultas.json");

test("el reel de motion design valida", () => {
  assert.deepEqual(validarGuion(motion()).errores, []);
});

test("las escenas nuevas son solo para reels", () => {
  for (const comp of ["chat", "pasos", "navegador", "lista"]) {
    const g = carrusel();
    const esc = motion().escenas.find((e) => e.componente === comp);
    for (const k of ["duracion_s", "narracion", "transicion"]) delete esc[k];
    g.escenas[1] = esc;
    rechaza(g, `"${comp}" es solo para reels`);
  }
});

test("transicion y concepto solo en un reel", () => {
  const g = carrusel();
  g.escenas[0].transicion = "zoom";
  rechaza(g, 'no admite "transicion"');
  const h = carrusel();
  h.concepto = "algo";
  rechaza(h, 'solo un reel lleva "concepto"');
});

test("rechaza una transición o un efecto desconocidos", () => {
  const g = motion();
  g.escenas[0].transicion = "espiral";
  rechaza(g, "valor no permitido");
  const h = motion();
  h.escenas[0].efecto = "rebote";
  rechaza(h, "valor no permitido");
});

test("el navegador necesita imagen o titulo y una url simple", () => {
  const g = motion();
  const nav = g.escenas.find((e) => e.componente === "navegador");
  delete nav.titulo;
  rechaza(g, 'necesita "imagen" o "titulo"');
  const h = motion();
  h.escenas.find((e) => e.componente === "navegador").url = "javascript:alert(1)";
  rechaza(h, "formato inválido");
});

test("el chat valida quién habla y la hora", () => {
  const g = motion();
  g.escenas.find((e) => e.componente === "chat").mensajes[0].de = "bot";
  rechaza(g, "valor no permitido");
  const h = motion();
  h.escenas.find((e) => e.componente === "chat").mensajes[0].hora = "tarde";
  rechaza(h, "formato inválido");
});

test("audio.sin_subtitulos: escenas donde la pantalla ya dice lo de la voz", () => {
  const g = JSON.parse(readFileSync(new URL("../ejemplos/reel-voz-turnos.json", import.meta.url), "utf8"));
  g.audio.sin_subtitulos = [0, 2];
  assert.equal(validarGuion(g).ok, true);
  g.audio.sin_subtitulos = ["a"];
  assert.equal(validarGuion(g).ok, false);
});

test("presentador: el personaje habla a cámara, solo en reels", () => {
  assert.deepEqual(validarGuion(leer("reel-personaje.json")).errores, []);
  const g = leer("carrusel-senales-web.json");
  g.escenas[1] = { componente: "presentador", texto: "Hola" };
  assert.equal(validarGuion(g).ok, false);
});

test("presentador: pose del personaje, solo las que tienen imagen", () => {
  const g = leer("reel-personaje.json");
  const i = g.escenas.findIndex((e) => e.componente === "presentador");
  for (const pose of ["neutral", "senala", "sorprendido", "pulgar", "pensativo", "risa"]) {
    g.escenas[i].pose = pose;
    assert.equal(validarGuion(g).ok, true, pose);
    if (pose !== "neutral") assert.ok(existsSync(new URL(`../public/personaje/${pose}.webp`, import.meta.url)), pose);
  }
  g.escenas[i].pose = "bailando";
  assert.equal(validarGuion(g).ok, false);
});

test("bocaEn: abre la boca mientras habla y la cierra en las pausas", async () => {
  const { bocaEn } = await import("../src/marca/boca.ts");
  const palabras = [{ w: "Hola", t: 0.2 }, { w: "che,", t: 0.5 }, { w: "todo", t: 2.0 }];
  assert.equal(bocaEn(palabras, 0.1, 30), "cerrada");
  assert.notEqual(bocaEn(palabras, 0.2, 30), "cerrada");
  assert.equal(bocaEn(palabras, 1.5, 30), "cerrada");
});

test("pestanea: parpadea cada pocos segundos, 3 cuadros", async () => {
  const { pestanea } = await import("../src/marca/boca.ts");
  const cerrados = Array.from({ length: 30 * 10 }, (_, f) => pestanea(f, 30)).filter(Boolean).length;
  assert.ok(cerrados >= 6 && cerrados <= 12, String(cerrados));
  assert.equal(pestanea(0, 30), false);
});
