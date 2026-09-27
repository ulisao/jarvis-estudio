"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const JV = require("../jarvis-voice.js");
const { createDocument } = require("./fake-dom.js");

const STATUS_URL = "https://jarvis.example.com/voice/status";
const WA = "https://wa.me/5493472000000";
const ENABLED = { enabled: true, reason: "ok", whatsapp_url: WA, public_key: "pk-test", assistant_id: "asst-123" };
const PRESUPUESTO = { enabled: false, reason: "presupuesto", whatsapp_url: WA, public_key: "", assistant_id: "" };

const flush = () => new Promise((r) => setImmediate(r));

function fakeFetch(body, { ok = true, fail = false } = {}) {
  const calls = [];
  const fn = async (url, opts) => {
    calls.push({ url, opts });
    if (fail) throw new TypeError("Failed to fetch");
    return { ok, json: async () => body };
  };
  fn.calls = calls;
  return fn;
}

class FakeVapi {
  constructor(key) {
    this.key = key;
    this.handlers = {};
    this.started = [];
    this.stopped = 0;
    FakeVapi.instances.push(this);
  }
  on(ev, fn) {
    (this.handlers[ev] ||= []).push(fn);
  }
  emit(ev, arg) {
    (this.handlers[ev] || []).forEach((fn) => fn(arg));
  }
  async start(id) {
    this.started.push(id);
    if (FakeVapi.startError) throw FakeVapi.startError;
    return { id: "call-1" };
  }
  stop() {
    this.stopped += 1;
  }
}
FakeVapi.instances = [];

function fakeLoader(mod = { default: FakeVapi }) {
  const fn = async () => {
    fn.calls += 1;
    return mod;
  };
  fn.calls = 0;
  return fn;
}

test.beforeEach(() => {
  FakeVapi.instances = [];
  FakeVapi.startError = null;
});

async function setup(status, fetchOpts, extra = {}) {
  const doc = createDocument();
  const loadSdk = fakeLoader(extra.mod);
  const fetch = fakeFetch(status, fetchOpts);
  const res = await JV.init({ document: doc, statusUrl: STATUS_URL, fetch, loadSdk, cssUrl: "https://x/jv.css", ...extra });
  const root = doc.body.querySelector(".jv-root");
  return { doc, loadSdk, fetch, res, root };
}

// --- decideView ---------------------------------------------------------------------

test("decideView: habilitado → voz", () => {
  assert.deepEqual(JV.decideView(ENABLED), { view: "voice", publicKey: "pk-test", assistantId: "asst-123", whatsappUrl: WA });
});

test("decideView: presupuesto → WhatsApp", () => {
  assert.deepEqual(JV.decideView(PRESUPUESTO), { view: "whatsapp", whatsappUrl: WA });
});

test("decideView: sin whatsapp → nada", () => {
  assert.deepEqual(JV.decideView({ ...PRESUPUESTO, whatsapp_url: "" }), { view: "none" });
  assert.deepEqual(JV.decideView({ enabled: false, reason: "sin_configurar", whatsapp_url: "" }), { view: "none" });
});

test("decideView: status nulo usa el respaldo o nada", () => {
  assert.deepEqual(JV.decideView(null), { view: "none" });
  assert.deepEqual(JV.decideView(null, WA), { view: "whatsapp", whatsappUrl: WA });
});

test("decideView: enabled sin clave o sin assistant no habilita voz", () => {
  assert.equal(JV.decideView({ ...ENABLED, public_key: "" }).view, "whatsapp");
  assert.equal(JV.decideView({ ...ENABLED, assistant_id: null }).view, "whatsapp");
  assert.equal(JV.decideView({ ...ENABLED, enabled: "true" }).view, "whatsapp");
});

test("decideView: solo acepta links https", () => {
  assert.deepEqual(JV.decideView({ ...PRESUPUESTO, whatsapp_url: "javascript:alert(1)" }), { view: "none" });
  assert.deepEqual(JV.decideView({ ...PRESUPUESTO, whatsapp_url: "http://wa.me/1" }), { view: "none" });
});

// --- máquina de estados --------------------------------------------------------------

test("nextState: transiciones", () => {
  assert.equal(JV.nextState("idle", "click"), "connecting");
  assert.equal(JV.nextState("connecting", "call-start"), "in_call");
  assert.equal(JV.nextState("in_call", "click"), "ended");
  assert.equal(JV.nextState("in_call", "call-end"), "ended");
  assert.equal(JV.nextState("in_call", "error"), "error");
  assert.equal(JV.nextState("ended", "click"), "connecting");
  assert.equal(JV.nextState("error", "click"), "connecting");
  assert.equal(JV.nextState("error", "call-end"), "error");
  assert.equal(JV.nextState("idle", "call-start"), "idle");
});

test("vapiClass: formatos del módulo ESM", () => {
  class V {}
  assert.equal(JV.vapiClass({ default: V }), V);
  assert.equal(JV.vapiClass({ default: { default: V } }), V);
  assert.equal(JV.vapiClass({ Vapi: V }), V);
  assert.equal(JV.vapiClass(V), V);
  assert.equal(JV.vapiClass({}), null);
});

// --- init + DOM ----------------------------------------------------------------------

test("status habilitado → botón de voz con aviso y aria-live", async () => {
  const { root, fetch, doc } = await setup(ENABLED);
  assert.equal(fetch.calls[0].url, STATUS_URL);
  assert.equal(fetch.calls[0].opts.cache, "no-store");
  assert.equal(root.getAttribute("data-jv-view"), "voice");
  const btn = root.querySelector(".jv-btn--voice");
  assert.equal(btn.tagName, "BUTTON");
  assert.equal(btn.getAttribute("type"), "button");
  assert.equal(btn.textContent, "Hablar con el asistente");
  assert.equal(root.querySelector(".jv-note").textContent, "Asistente automático · la conversación puede quedar grabada");
  assert.equal(root.querySelector(".jv-status").getAttribute("aria-live"), "polite");
  assert.equal(root.querySelector(".jv-btn--wa"), null);
  assert.equal(doc.head.children[0].getAttribute("href"), "https://x/jv.css");
});

test("presupuesto cortado → link a WhatsApp", async () => {
  const { root } = await setup(PRESUPUESTO);
  assert.equal(root.getAttribute("data-jv-view"), "whatsapp");
  assert.equal(root.querySelector(".jv-btn--voice"), null);
  const a = root.querySelector(".jv-btn--wa");
  assert.equal(a.tagName, "A");
  assert.equal(a.getAttribute("href"), WA);
  assert.equal(a.textContent, "Escribinos por WhatsApp");
  assert.match(a.getAttribute("rel"), /noopener/);
});

test("sin whatsapp → no muestra nada (ni CSS)", async () => {
  const { root, doc } = await setup({ ...PRESUPUESTO, whatsapp_url: "" });
  assert.equal(root, null);
  assert.equal(doc.body.children.length, 0);
  assert.equal(doc.head.children.length, 0);
});

test("fetch falla → nada (fail closed)", async () => {
  const { root } = await setup(null, { fail: true });
  assert.equal(root, null);
});

test("fetch falla con respaldo → WhatsApp, nunca voz", async () => {
  const { root } = await setup(null, { fail: true }, { whatsappUrl: WA });
  assert.equal(root.getAttribute("data-jv-view"), "whatsapp");
});

test("status HTTP 500 → nada", async () => {
  const { root } = await setup(ENABLED, { ok: false });
  assert.equal(root, null);
});

// --- llamada -------------------------------------------------------------------------

test("el SDK no se carga hasta el click", async () => {
  const { root, loadSdk } = await setup(ENABLED);
  await flush();
  assert.equal(loadSdk.calls, 0);
  assert.equal(FakeVapi.instances.length, 0);
  root.querySelector(".jv-btn--voice").click();
  await flush();
  assert.equal(loadSdk.calls, 1);
  assert.equal(FakeVapi.instances[0].key, "pk-test");
  assert.deepEqual(FakeVapi.instances[0].started, ["asst-123"]);
});

test("estados de la llamada: conectando → en llamada → cortar → terminado → otra vez", async () => {
  const { root, loadSdk } = await setup(ENABLED);
  const btn = root.querySelector(".jv-btn--voice");
  const live = root.querySelector(".jv-status");

  btn.click();
  assert.equal(btn.getAttribute("data-jv-state"), "connecting");
  assert.equal(btn.textContent, "Conectando…");
  assert.equal(btn.getAttribute("aria-busy"), "true");
  assert.match(live.textContent, /Conectando/);
  await flush();

  const vapi = FakeVapi.instances[0];
  vapi.emit("call-start");
  assert.equal(btn.getAttribute("data-jv-state"), "in_call");
  assert.equal(btn.textContent, "Cortar");
  assert.match(live.textContent, /En llamada/);

  btn.click();
  assert.equal(vapi.stopped, 1);
  assert.equal(btn.getAttribute("data-jv-state"), "ended");
  vapi.emit("call-end");
  assert.equal(btn.textContent, "Volver a llamar");
  assert.match(live.textContent, /terminada/);

  btn.click();
  await flush();
  assert.equal(loadSdk.calls, 1, "reusa el SDK");
  assert.equal(FakeVapi.instances.length, 1, "reusa la instancia");
  assert.deepEqual(vapi.started, ["asst-123", "asst-123"]);
  assert.equal(btn.getAttribute("data-jv-state"), "connecting");
});

test("call-end del lado del asistente → terminado", async () => {
  const { root } = await setup(ENABLED);
  const btn = root.querySelector(".jv-btn--voice");
  btn.click();
  await flush();
  FakeVapi.instances[0].emit("call-start");
  FakeVapi.instances[0].emit("call-end");
  assert.equal(btn.getAttribute("data-jv-state"), "ended");
});

test("evento error → estado error con fallback a WhatsApp", async () => {
  const { root } = await setup(ENABLED);
  const btn = root.querySelector(".jv-btn--voice");
  btn.click();
  await flush();
  const warn = console.warn;
  console.warn = () => {};
  try {
    FakeVapi.instances[0].emit("error", new Error("sin micrófono"));
  } finally {
    console.warn = warn;
  }
  assert.equal(btn.getAttribute("data-jv-state"), "error");
  assert.equal(btn.textContent, "Reintentar");
  assert.match(root.querySelector(".jv-status").textContent, /WhatsApp/);
  assert.equal(root.querySelector(".jv-btn--wa").getAttribute("href"), WA);
  FakeVapi.instances[0].emit("call-end");
  assert.equal(btn.getAttribute("data-jv-state"), "error");
});

test("start rechazado (micrófono denegado) → error; sin WhatsApp no agrega link", async () => {
  FakeVapi.startError = new Error("NotAllowedError");
  const { root } = await setup({ ...ENABLED, whatsapp_url: "" });
  const btn = root.querySelector(".jv-btn--voice");
  const warn = console.warn;
  console.warn = () => {};
  try {
    btn.click();
    await flush();
  } finally {
    console.warn = warn;
  }
  assert.equal(btn.getAttribute("data-jv-state"), "error");
  assert.equal(root.querySelector(".jv-btn--wa"), null);
  assert.equal(root.querySelector(".jv-status").textContent, "No pudimos conectar la llamada.");
});

test("el SDK no carga → error y se puede reintentar", async () => {
  const doc = createDocument();
  let n = 0;
  const loadSdk = async () => {
    n += 1;
    if (n === 1) throw new Error("CDN caído");
    return { default: FakeVapi };
  };
  const warn = console.warn;
  console.warn = () => {};
  try {
    await JV.init({ document: doc, statusUrl: STATUS_URL, fetch: fakeFetch(ENABLED), loadSdk });
    const btn = doc.body.querySelector(".jv-btn--voice");
    btn.click();
    await flush();
    assert.equal(btn.getAttribute("data-jv-state"), "error");
    btn.click();
    await flush();
    assert.equal(n, 2);
    assert.equal(btn.getAttribute("data-jv-state"), "connecting");
    assert.deepEqual(FakeVapi.instances[0].started, ["asst-123"]);
  } finally {
    console.warn = warn;
  }
});

test("cortar mientras carga el SDK no arranca la llamada", async () => {
  let release;
  const gate = new Promise((r) => (release = r));
  const doc = createDocument();
  await JV.init({
    document: doc,
    statusUrl: STATUS_URL,
    fetch: fakeFetch(ENABLED),
    loadSdk: async () => {
      await gate;
      return { default: FakeVapi };
    },
  });
  const btn = doc.body.querySelector(".jv-btn--voice");
  btn.click();
  btn.click();
  assert.equal(btn.getAttribute("data-jv-state"), "ended");
  release();
  await flush();
  assert.deepEqual(FakeVapi.instances[0].started, []);
});

// --- autoInit + archivo --------------------------------------------------------------

test("autoInit lee los data-* del script y arma la URL del CSS", async () => {
  const doc = createDocument();
  const attrs = { src: "https://jarvis.example.com/static/jarvis-voice.js", "data-status-url": STATUS_URL };
  doc.currentScript = { getAttribute: (k) => (k in attrs ? attrs[k] : null) };
  const fetch = fakeFetch(PRESUPUESTO);
  const orig = globalThis.fetch;
  globalThis.fetch = fetch;
  try {
    JV.autoInit(doc);
    await flush();
  } finally {
    globalThis.fetch = orig;
  }
  assert.equal(fetch.calls[0].url, STATUS_URL);
  assert.equal(doc.head.children[0].getAttribute("href"), "https://jarvis.example.com/static/jarvis-voice.css");
  assert.equal(doc.body.querySelector(".jv-root").getAttribute("data-jv-view"), "whatsapp");
});

test("autoInit sin data-status-url no hace nada", async () => {
  const doc = createDocument();
  doc.currentScript = { getAttribute: (k) => (k === "src" ? "jarvis-voice.js" : null) };
  JV.autoInit(doc);
  await flush();
  assert.equal(doc.body.children.length, 0);
});

test("SDK con versión fija y sin claves en el código", () => {
  assert.match(JV.SDK_URL, /^https:\/\/cdn\.jsdelivr\.net\/npm\/@vapi-ai\/web@\d+\.\d+\.\d+\/\+esm$/);
  const src = fs.readFileSync(path.join(__dirname, "..", "jarvis-voice.js"), "utf8");
  assert.doesNotMatch(src, /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/i);
});

test("CSS: solo clases jv-, safe-area y reduced-motion", () => {
  const css = fs.readFileSync(path.join(__dirname, "..", "jarvis-voice.css"), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
  const selectors = css
    .replace(/@media[^{]*\{/g, "")
    .split("}")
    .map((b) => b.split("{")[0].trim())
    .filter(Boolean);
  for (const sel of selectors) {
    for (const part of sel.split(",")) assert.match(part.trim(), /^\.jv-/, `selector fuera de namespace: ${part}`);
  }
  assert.match(css, /safe-area-inset-bottom/);
  assert.match(css, /prefers-reduced-motion/);
  assert.match(css, /min-height:\s*(4[8-9]|[5-9]\d)px/);
  assert.match(css, /:focus-visible/);
});
