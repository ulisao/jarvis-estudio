import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import { ROOT, findCompletar, placeholdersPendientes, renderFlow, slug, validateContent } from "../lib/render.mjs";

const ejemplo = () => JSON.parse(readFileSync(path.join(ROOT, "content.example.json"), "utf8"));
const BASE_COMUN = ["version", "nombre", "rubro", "eslogan", "direccion", "localidad", "whatsapp", "horarios", "servicios"];

function correrRender(env, args = []) {
  return spawnSync(process.execPath, [path.join(ROOT, "scripts", "render.mjs"), ...args], {
    cwd: ROOT,
    env: { ...process.env, ...env },
    encoding: "utf8",
  });
}

function renderAArchivo(content) {
  const dir = mkdtempSync(path.join(tmpdir(), "bot-wa-"));
  const contentPath = path.join(dir, "content.json");
  const out = path.join(dir, "flow.json");
  writeFileSync(contentPath, JSON.stringify(content));
  const r = correrRender({ CONTENT_PATH: contentPath, OUT_PATH: out });
  return { r, out };
}

// Ejecuta el nodo Code "Armar respuesta" del flujo generado, como lo haría n8n.
function ejecutarArmar(flow, bodies, staticData = {}) {
  const nodo = flow.nodes.find((n) => n.name === "Armar respuesta");
  const fn = new Function("$input", "$getWorkflowStaticData", nodo.parameters.jsCode);
  const items = bodies.map((body) => ({ json: { body, headers: {}, query: {} } }));
  return fn({ all: () => items }, () => staticData).map((i) => i.json);
}

function mensaje(texto, { from = "5493472111111", id = `wamid.${Math.random()}` } = {}) {
  return {
    object: "whatsapp_business_account",
    entry: [
      {
        id: "WABA_ID",
        changes: [
          {
            field: "messages",
            value: {
              messaging_product: "whatsapp",
              metadata: { display_phone_number: "5493472000000", phone_number_id: "123456789012345" },
              contacts: [{ wa_id: from, profile: { name: "Cliente Prueba" } }],
              messages: [{ from, id, timestamp: "1700000000", type: "text", text: { body: texto } }],
            },
          },
        ],
      },
    ],
  };
}

test("el ejemplo valida y cubre el formato base", () => {
  const c = ejemplo();
  assert.deepEqual(validateContent(c), { ok: true, errors: [] });
  for (const campo of BASE_COMUN) assert.ok(campo in c, campo);
  assert.ok(c.faqs.length >= 1);
});

test("contenido inválido falla con mensajes entendibles", () => {
  const sinFaqs = ejemplo();
  delete sinFaqs.faqs;
  let r = validateContent(sinFaqs);
  assert.equal(r.ok, false);
  assert.ok(r.errors.some((e) => e.includes('"faqs"')), r.errors.join("\n"));

  const mal = ejemplo();
  mal.derivar_a.email = "no-es-un-email";
  mal.faqs[0].respuesta = "   ";
  mal.faqz = [];
  r = validateContent(mal);
  assert.equal(r.ok, false);
  assert.ok(r.errors.some((e) => e.startsWith("derivar_a.email")), r.errors.join("\n"));
  assert.ok(r.errors.some((e) => e.startsWith("faqs.0.respuesta")), r.errors.join("\n"));
  assert.ok(r.errors.some((e) => e.includes('"faqz"')), r.errors.join("\n"));

  const completar = ejemplo();
  completar.whatsapp = "[COMPLETAR]";
  completar.derivar_a.email = "[COMPLETAR]";
  assert.equal(validateContent(completar).ok, true);
  assert.ok(findCompletar(completar).includes("derivar_a.email"));
});

test("npm run render falla (exit 1) con content inválido y no genera flujo", () => {
  const malo = ejemplo();
  malo.horarios = [];
  const { r } = renderAArchivo(malo);
  assert.equal(r.status, 1);
  assert.match(r.stderr, /horarios: tiene que tener al menos 1/);
});

test("--estricto falla si queda [COMPLETAR]", () => {
  const dir = mkdtempSync(path.join(tmpdir(), "bot-wa-"));
  const r = correrRender({ CONTENT_PATH: path.join(ROOT, "content.example.json"), OUT_PATH: path.join(dir, "f.json") }, ["--estricto"]);
  assert.equal(r.status, 1);
  assert.match(r.stderr, /--estricto/);
});

test("dist/flow.json es un export de n8n válido, sin placeholders ni secretos", () => {
  const { r, out } = renderAArchivo(ejemplo());
  assert.equal(r.status, 0, r.stderr);
  const raw = readFileSync(out, "utf8");
  const flow = JSON.parse(raw);

  assert.match(flow.id, /^[A-Za-z0-9]{16}$/, "n8n import exige id de workflow");
  assert.equal(typeof flow.name, "string");
  assert.ok(Array.isArray(flow.nodes) && flow.nodes.length > 0);
  assert.equal(typeof flow.connections, "object");
  assert.equal(typeof flow.settings, "object");
  assert.equal(flow.active, false);

  const nombres = new Set();
  for (const n of flow.nodes) {
    assert.equal(typeof n.name, "string", JSON.stringify(n));
    assert.ok(!nombres.has(n.name), `nombre repetido: ${n.name}`);
    nombres.add(n.name);
    assert.match(n.type, /^n8n-nodes-base\.[A-Za-z]+$/, n.name);
    assert.equal(typeof n.typeVersion, "number", n.name);
    assert.ok(Array.isArray(n.position) && n.position.length === 2, n.name);
    assert.equal(typeof n.parameters, "object", n.name);
    assert.equal(n.credentials, undefined, `${n.name}: las credenciales se eligen en n8n, no van en el JSON`);
  }
  const ids = flow.nodes.map((n) => n.id);
  assert.equal(new Set(ids).size, ids.length, "ids de nodo repetidos");

  for (const [origen, tipos] of Object.entries(flow.connections)) {
    assert.ok(nombres.has(origen), `conexión desde nodo inexistente: ${origen}`);
    for (const salidas of Object.values(tipos)) {
      for (const salida of salidas) {
        for (const destino of salida) assert.ok(nombres.has(destino.node), `conexión a nodo inexistente: ${destino.node}`);
      }
    }
  }

  // Webhooks de la Cloud API: GET (verificación) y POST (mensajes) en el mismo path.
  const hooks = flow.nodes.filter((n) => n.type === "n8n-nodes-base.webhook");
  assert.deepEqual(hooks.map((h) => h.parameters.httpMethod).sort(), ["GET", "POST"]);
  assert.equal(hooks[0].parameters.path, "whatsapp-panaderia-la-espiga");
  assert.equal(hooks[0].parameters.path, hooks[1].parameters.path);
  for (const h of hooks) assert.match(h.webhookId, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);

  const http = flow.nodes.find((n) => n.type === "n8n-nodes-base.httpRequest");
  assert.match(http.parameters.url, /^=https:\/\/graph\.facebook\.com\/v\d+\.\d+\/\{\{ \$json\.phone_number_id \}\}\/messages$/);
  assert.equal(http.parameters.authentication, "genericCredentialType");

  assert.deepEqual(placeholdersPendientes(flow), []);
  assert.doesNotMatch(raw, /__JARVIS_/);
  // Nada que parezca un secreto: tokens de Meta (EAA...), Bearer con valor, contraseñas.
  assert.doesNotMatch(raw, /EAA[A-Za-z0-9]{20,}/);
  assert.doesNotMatch(raw, /Bearer [A-Za-z0-9._-]{16,}/);
  assert.doesNotMatch(raw, /"(password|accessToken|access_token|appSecret|app_secret)"/i);

  // El render es determinístico.
  assert.deepEqual(renderFlow(ejemplo()), renderFlow(ejemplo()));
});

test("el bot responde horarios, dirección, precios y FAQs", () => {
  const flow = renderFlow(ejemplo());
  const [h] = ejecutarArmar(flow, [mensaje("Hola! a qué hora abren el domingo?")]);
  assert.equal(h.intencion, "horarios");
  assert.equal(h.to, "5493472111111");
  assert.equal(h.phone_number_id, "123456789012345");
  assert.match(h.respuesta, /Domingos y feriados: 8 a 13/);
  assert.equal(h.derivar, false);

  assert.match(ejecutarArmar(flow, [mensaje("DÓNDE están ubicados")])[0].respuesta, /Av\. Colón 1234, Marcos Juárez/);
  const p = ejecutarArmar(flow, [mensaje("cuánto sale la docena de medialunas?")])[0];
  assert.equal(p.intencion, "precios");
  assert.match(p.respuesta, /Docena de medialunas: \$3000/);
  assert.match(p.respuesta, /Tortas por encargo: consultar/);

  assert.equal(ejecutarArmar(flow, [mensaje("cuánto sale el envío?")])[0].intencion, "faq");
  assert.match(ejecutarArmar(flow, [mensaje("aceptan Mercado Pago?")])[0].respuesta, /transferencia/);
  assert.equal(ejecutarArmar(flow, [mensaje("2")])[0].intencion, "direccion");
  const menu = ejecutarArmar(flow, [mensaje("hola")])[0];
  assert.equal(menu.intencion, "saludo");
  assert.match(menu.respuesta, /1\. Horarios/);
  assert.doesNotMatch(menu.respuesta, /COMPLETAR/);
  assert.equal(ejecutarArmar(flow, [mensaje("qwerty")])[0].intencion, "no_entendi");
});

test("sin precios cargados no inventa: deriva la consulta", () => {
  const c = ejemplo();
  for (const s of c.servicios) delete s.precio;
  const r = ejecutarArmar(renderFlow(c), [mensaje("precios?")])[0];
  assert.doesNotMatch(r.respuesta, /\$/);
  assert.match(r.respuesta, /consulta/);
});

test("derivar a humano: responde, avisa al dueño y pausa el bot para ese número", () => {
  const flow = renderFlow(ejemplo());
  const memoria = {};
  const [r] = ejecutarArmar(flow, [mensaje("quiero hablar con una persona")], memoria);
  assert.equal(r.derivar, true);
  assert.match(r.respuesta, /persona del equipo/);
  assert.match(r.aviso, /\+5493472111111/);
  assert.match(r.aviso, /Cliente Prueba/);
  assert.equal(ejecutarArmar(flow, [mensaje("hola?")], memoria).length, 0, "en pausa no contesta");
  assert.equal(ejecutarArmar(flow, [mensaje("hola", { from: "5493472999999" })], memoria).length, 1, "otros sí");

  // FAQ con respuesta [COMPLETAR]: no se manda "[COMPLETAR]" al cliente, se deriva.
  const t = ejecutarArmar(flow, [mensaje("tienen cosas sin tacc?", { from: "5493472888888" })], {})[0];
  assert.equal(t.derivar, true);
  assert.doesNotMatch(t.respuesta, /COMPLETAR/);

  const email = flow.nodes.find((n) => n.type === "n8n-nodes-base.emailSend");
  assert.equal(email.parameters.toEmail, "duenio@example.com");
  assert.ok(flow.connections["¿Derivar a humano?"].main[0].some((c) => c.node === email.name));
});

test("ignora estados de entrega, payloads ajenos y mensajes repetidos", () => {
  const flow = renderFlow(ejemplo());
  const estado = {
    object: "whatsapp_business_account",
    entry: [{ changes: [{ value: { metadata: { phone_number_id: "1" }, statuses: [{ id: "x", status: "delivered" }] } }] }],
  };
  assert.equal(ejecutarArmar(flow, [estado, { object: "otra_cosa" }]).length, 0);
  const memoria = {};
  const m = mensaje("hola", { id: "wamid.fijo" });
  assert.equal(ejecutarArmar(flow, [m], memoria).length, 1);
  assert.equal(ejecutarArmar(flow, [m], memoria).length, 0);
});

test("el nodo Verificar token solo acepta el token configurado", () => {
  const flow = renderFlow(ejemplo());
  const code = flow.nodes.find((n) => n.name === "Verificar token").parameters.jsCode;
  const correr = (js, query) => new Function("$input", js)({ all: () => [{ json: { query } }] })[0].json;
  const q = { "hub.mode": "subscribe", "hub.verify_token": "CAMBIAR-EN-N8N", "hub.challenge": "123" };
  assert.equal(correr(code, q).ok, false, "sin configurar rechaza incluso el valor por defecto");
  const configurado = code.replace("const VERIFY_TOKEN = 'CAMBIAR-EN-N8N'", "const VERIFY_TOKEN = 'token-de-prueba-largo'");
  assert.deepEqual(correr(configurado, { ...q, "hub.verify_token": "token-de-prueba-largo" }), { ok: true, challenge: "123" });
  assert.equal(correr(configurado, { ...q, "hub.verify_token": "otro" }).ok, false);
});

test("slug", () => {
  assert.equal(slug("Panadería La Espiga"), "panaderia-la-espiga");
  assert.equal(slug("[COMPLETAR]"), "completar");
  assert.equal(slug("¡¡!!"), "comercio");
});
