import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import {
  ROOT,
  findCompletar,
  placeholdersPendientes,
  primerMensaje,
  renderAssistant,
  renderPrompt,
  validateContent,
} from "../lib/render.mjs";

const ejemplo = () => JSON.parse(readFileSync(path.join(ROOT, "content.example.json"), "utf8"));
const BASE_COMUN = ["version", "nombre", "rubro", "eslogan", "direccion", "localidad", "whatsapp", "horarios", "servicios"];

function correrRender(env, args = []) {
  return spawnSync(process.execPath, [path.join(ROOT, "scripts", "render.mjs"), ...args], {
    cwd: ROOT,
    env: { ...process.env, ...env },
    encoding: "utf8",
  });
}

function renderAArchivo(content, args = []) {
  const dir = mkdtempSync(path.join(tmpdir(), "recepcionista-"));
  const contentPath = path.join(dir, "content.json");
  const out = path.join(dir, "assistant.json");
  writeFileSync(contentPath, JSON.stringify(content));
  const r = correrRender({ CONTENT_PATH: contentPath, OUT_PATH: out }, args);
  return { r, out };
}

const prompt = (a) => a.model.messages.find((m) => m.role === "system").content;

test("el ejemplo valida y cubre el formato base", () => {
  const c = ejemplo();
  assert.deepEqual(validateContent(c), { ok: true, errors: [] });
  for (const campo of BASE_COMUN) assert.ok(campo in c, campo);
  for (const campo of ["faqs", "derivar_a", "agenda", "saludo", "voz"]) assert.ok(campo in c, campo);
});

test("contenido inválido falla con mensajes entendibles", () => {
  const sinAgenda = ejemplo();
  delete sinAgenda.agenda;
  let r = validateContent(sinAgenda);
  assert.equal(r.ok, false);
  assert.ok(r.errors.some((e) => e.includes('"agenda"')), r.errors.join("\n"));

  const mal = ejemplo();
  mal.derivar_a = { nombre: "Carla" };
  mal.servicios[0].precio = "[COMPLETAR]";
  mal.agenda = { toma_turnos: true };
  mal.faqz = [];
  r = validateContent(mal);
  assert.equal(r.ok, false);
  assert.ok(r.errors.some((e) => e.startsWith("derivar_a: tiene que tener al menos uno")), r.errors.join("\n"));
  assert.ok(r.errors.some((e) => e.startsWith("servicios.0.precio: no admite")), r.errors.join("\n"));
  assert.ok(r.errors.some((e) => e.startsWith("agenda:")), r.errors.join("\n"));
  assert.ok(r.errors.some((e) => e.includes('"faqz"')), r.errors.join("\n"));

  const otros = ejemplo();
  otros.derivar_a.email = "no-es-email";
  otros.voz = { proveedor: "otra", id: "x" };
  otros.saludo = "[COMPLETAR]";
  r = validateContent(otros);
  assert.equal(r.ok, false);
  assert.ok(r.errors.some((e) => e.startsWith("derivar_a.email")), r.errors.join("\n"));
  assert.ok(r.errors.some((e) => e.startsWith("voz.proveedor")), r.errors.join("\n"));
  assert.ok(r.errors.some((e) => e.startsWith("saludo")), r.errors.join("\n"));

  const sinTurnos = ejemplo();
  sinTurnos.agenda = { toma_turnos: false };
  delete sinTurnos.saludo;
  delete sinTurnos.voz;
  assert.equal(validateContent(sinTurnos).ok, true);

  const completar = ejemplo();
  completar.whatsapp = "[COMPLETAR]";
  completar.derivar_a.whatsapp = "[COMPLETAR]";
  completar.faqs[0].respuesta = "[COMPLETAR]";
  assert.equal(validateContent(completar).ok, true);
  assert.ok(findCompletar(completar).includes("derivar_a.whatsapp"));
});

test("npm run render falla (exit 1) con content inválido", () => {
  const malo = ejemplo();
  malo.horarios = [];
  const { r } = renderAArchivo(malo);
  assert.equal(r.status, 1);
  assert.match(r.stderr, /horarios: tiene que tener al menos 1/);
});

test("--estricto falla si queda [COMPLETAR] y pasa sin ellos", () => {
  let { r } = renderAArchivo(ejemplo(), ["--estricto"]);
  assert.equal(r.status, 1);
  assert.match(r.stderr, /--estricto/);

  const completo = ejemplo();
  completo.faqs[2].respuesta = "No, pero se estaciona en la calle.";
  ({ r } = renderAArchivo(completo, ["--estricto"]));
  assert.equal(r.status, 0, r.stderr);
});

test("dist/assistant.json: primera frase, límites, modelo y sin placeholders ni secretos", () => {
  const { r, out } = renderAArchivo(ejemplo());
  assert.equal(r.status, 0, r.stderr);
  const raw = readFileSync(out, "utf8");
  const a = JSON.parse(raw);

  assert.equal(
    a.firstMessage,
    "Hola, soy el asistente automático de Peluquería Estilo Norte. Esta conversación puede quedar grabada. ¿Querés sacar un turno o tenés alguna consulta?",
  );
  assert.equal(a.firstMessageMode, "assistant-speaks-first");
  assert.equal(a.maxDurationSeconds, 300);
  assert.equal(a.silenceTimeoutSeconds, 20);
  assert.equal(a.model.provider, "anthropic");
  assert.equal(a.model.model, "claude-haiku-4-5");
  assert.equal(a.transcriber.language, "es");
  assert.equal(a.artifactPlan.recordingEnabled, true);
  assert.deepEqual(a.voice, { provider: "azure", voiceId: "es-AR-ElenaNeural" });
  assert.ok(a.name.length <= 40, a.name);

  // Sin webhooks: ni al de Jarvis ni a ninguno. Solo la tool nativa endCall.
  assert.deepEqual(a.model.tools, [{ type: "endCall" }]);
  assert.equal(a.server, undefined);
  assert.equal(a.serverUrl, undefined);
  assert.equal(a.serverMessages, undefined);
  assert.doesNotMatch(raw, /https?:\/\//);
  assert.doesNotMatch(raw, /voice\/webhook|jarvis/i);

  assert.deepEqual(placeholdersPendientes(a), []);
  assert.doesNotMatch(raw, /\$\{/);
  assert.doesNotMatch(raw, /X-Vapi-Secret|Bearer |sk-[A-Za-z0-9]/);
  assert.doesNotMatch(raw, /"(apiKey|api_key|secret|password|token|privateKey|publicKey)"/i);

  assert.deepEqual(renderAssistant(ejemplo()), renderAssistant(ejemplo()), "determinístico");
});

test("la primera frase siempre se presenta como automático y avisa que graba", () => {
  const c = ejemplo();
  delete c.saludo;
  assert.equal(
    primerMensaje(c),
    "Hola, soy el asistente automático de Peluquería Estilo Norte. Esta conversación puede quedar grabada. ¿En qué te puedo ayudar?",
  );
  c.nombre = "[COMPLETAR]";
  assert.match(primerMensaje(c), /^Hola, soy el asistente automático de este comercio\. Esta conversación puede quedar grabada\. /);
});

function sinPreciosCargados(texto, c) {
  let resto = texto;
  for (const s of c.servicios) if (s.precio) resto = resto.split(s.precio).join("");
  return resto;
}

test("el prompt no trae precios que no estén cargados", () => {
  const c = ejemplo();
  const p = renderPrompt(c);
  assert.match(p, /\$8000 \(precio de ejemplo\)/);
  assert.match(p, /Alisado: .*Precio: no está cargado/);
  assert.doesNotMatch(sinPreciosCargados(p, c), /\$\s?\d|\d\s*pesos/i, "precio que no sale de servicios[].precio");

  for (const s of c.servicios) delete s.precio;
  const p2 = renderPrompt(c);
  assert.doesNotMatch(p2, /\$\s?\d|\d\s*pesos/i);
  assert.doesNotMatch(p2, /\$/);
});

test("el prompt usa el contenido: FAQs, turnos, derivación y [COMPLETAR]", () => {
  const c = ejemplo();
  const p = prompt(renderAssistant(c));
  assert.match(p, /Sos el asistente automático de Peluquería Estilo Norte/);
  assert.match(p, /San Martín 850, Marcos Juárez, Córdoba/);
  assert.match(p, /Sábados: 9 a 14/);
  assert.match(p, /R: Ejemplo: efectivo/);
  assert.match(p, /no tienen respuesta cargada[^]*¿Tienen estacionamiento\?/);
  assert.match(p, /Martes a viernes: 9 a 12:30 y 16 a 19:30/);
  assert.match(p, /45 minutos/);
  assert.match(p, /Contacto de Carla, la dueña: WhatsApp 3472000001; email duenia@example\.com/);
  assert.doesNotMatch(p, /COMPLETAR/);

  c.agenda = { toma_turnos: false };
  c.derivar_a = { whatsapp: "[COMPLETAR]" };
  c.direccion = "[COMPLETAR]";
  const p2 = renderPrompt(c);
  assert.match(p2, /no trabaja con turnos/);
  assert.match(p2, /WhatsApp del comercio 3472000000/, "sin contacto del dueño usa el WhatsApp del comercio");
  assert.match(p2, /Dirección: \(no está cargada\)/);
  assert.doesNotMatch(p2, /COMPLETAR/);

  c.whatsapp = "[COMPLETAR]";
  assert.match(renderPrompt(c), /No hay un contacto cargado/);
});

test("voz personalizada", () => {
  const c = ejemplo();
  c.voz = { proveedor: "azure", id: "es-AR-TomasNeural" };
  assert.deepEqual(renderAssistant(c).voice, { provider: "azure", voiceId: "es-AR-TomasNeural" });
  delete c.voz;
  assert.deepEqual(renderAssistant(c).voice, { provider: "azure", voiceId: "es-AR-ElenaNeural" });
});
