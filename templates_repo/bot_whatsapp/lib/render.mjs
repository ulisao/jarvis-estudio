// Validación de content.json y armado de dist/flow.json a partir de flow.template.json.
import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import Ajv from "ajv";

export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
export const COMPLETAR = "[COMPLETAR]";
export const GRAPH_VERSION = "v23.0";
const PLACEHOLDER = /__JARVIS_[A-Z_]+__/g;

const leer = (rel) => readFileSync(path.join(ROOT, rel), "utf8");
const schema = JSON.parse(leer("schema.json"));
const validateFn = new Ajv({ allErrors: true, strict: false }).compile(schema);

const MENSAJES = {
  required: (e) => `falta el campo obligatorio "${e.params.missingProperty}"`,
  additionalProperties: (e) => `campo desconocido "${e.params.additionalProperty}" (¿error de tipeo?)`,
  minItems: (e) => `tiene que tener al menos ${e.params.limit} elementos`,
  maxItems: (e) => `puede tener como máximo ${e.params.limit} elementos`,
  minLength: () => "no puede estar vacío",
  maxLength: (e) => `puede tener como máximo ${e.params.limit} caracteres`,
  type: (e) => `tiene que ser de tipo ${e.params.type}`,
  const: (e) => `tiene que valer ${JSON.stringify(e.params.allowedValue)}`,
  pattern: () => "no tiene el formato esperado",
  minimum: (e) => `tiene que ser como mínimo ${e.params.limit}`,
  maximum: (e) => `puede ser como máximo ${e.params.limit}`,
  anyOf: () => `valor inválido (ver formato en schema.json; se admite "${COMPLETAR}")`,
};

/** Valida un objeto ya parseado. Devuelve { ok, errors: string[] } con mensajes en castellano. */
export function validateContent(data) {
  if (validateFn(data)) return { ok: true, errors: [] };
  const errors = [];
  for (const e of validateFn.errors) {
    if (e.schemaPath.includes("/anyOf/")) continue; // el resumen de anyOf alcanza
    const donde = e.instancePath ? e.instancePath.slice(1).replaceAll("/", ".") : "(raíz)";
    const line = `${donde}: ${MENSAJES[e.keyword] ? MENSAJES[e.keyword](e) : e.message}`;
    if (!errors.includes(line)) errors.push(line);
  }
  return { ok: false, errors };
}

/** CONTENT_PATH > content.json > content.example.json (con aviso). */
export function resolveContentPath(env = process.env) {
  if (env.CONTENT_PATH) return { file: path.resolve(env.CONTENT_PATH), isExample: false };
  const real = path.join(ROOT, "content.json");
  if (existsSync(real)) return { file: real, isExample: false };
  return { file: path.join(ROOT, "content.example.json"), isExample: true };
}

/** Lee, parsea y valida. Tira Error con mensaje entendible si algo falla. */
export function loadContent(env = process.env) {
  const { file, isExample } = resolveContentPath(env);
  const nombre = path.relative(process.cwd(), file) || file;
  let raw;
  try {
    raw = readFileSync(file, "utf8");
  } catch {
    throw new Error(`No se encontró el archivo de contenido: ${nombre}`);
  }
  let data;
  try {
    data = JSON.parse(raw);
  } catch (err) {
    throw new Error(`${nombre} no es JSON válido: ${err.message}`);
  }
  const { ok, errors } = validateContent(data);
  if (!ok) throw new Error(`${nombre} no cumple schema.json:\n  - ${errors.join("\n  - ")}`);
  return { data, file, isExample };
}

/** Rutas (a.b.0.c) con "[COMPLETAR]", para avisarle a Ulises. */
export function findCompletar(value, prefix = "") {
  if (value === COMPLETAR) return [prefix || "(raíz)"];
  if (value && typeof value === "object") {
    return Object.entries(value).flatMap(([k, v]) => findCompletar(v, prefix ? `${prefix}.${k}` : k));
  }
  return [];
}

/** "Panadería La Espiga" -> "panaderia-la-espiga" */
export function slug(texto) {
  const s = String(texto)
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 40)
    .replace(/-+$/g, "");
  return s || "comercio";
}

/** UUID v4 con formato válido pero determinístico (mismo contenido -> mismo flujo). */
function uuidDe(semilla) {
  const h = createHash("sha256").update(semilla).digest("hex");
  const variante = ((parseInt(h[16], 16) & 0x3) | 0x8).toString(16);
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-4${h.slice(13, 16)}-${variante}${h.slice(17, 20)}-${h.slice(20, 32)}`;
}

const ALFANUM = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789";
function idWorkflow(semilla) {
  const bytes = createHash("sha256").update(`workflow:${semilla}`).digest();
  return Array.from(bytes.subarray(0, 16), (b) => ALFANUM[b % ALFANUM.length]).join("");
}

/** Arma el workflow de n8n (objeto) a partir de content.json ya validado. */
export function renderFlow(content, { graphVersion = GRAPH_VERSION } = {}) {
  const path_ = `whatsapp-${slug(content.nombre)}`;
  const email = content.derivar_a.email;
  const valores = {
    // n8n exige id de workflow (16 alfanuméricos). Fijo por comercio: reimportar actualiza el mismo flujo.
    __JARVIS_WORKFLOW_ID__: idWorkflow(path_),
    __JARVIS_NOMBRE__: content.nombre,
    __JARVIS_PATH__: path_,
    __JARVIS_WEBHOOK_ID_GET__: uuidDe(`${path_}:GET`),
    __JARVIS_WEBHOOK_ID_POST__: uuidDe(`${path_}:POST`),
    __JARVIS_GRAPH_VERSION__: graphVersion,
    __JARVIS_EMAIL_DUENO__: email,
    __JARVIS_CODE_VERIFICAR__: leer("src/verificar_token.js"),
    __JARVIS_CODE_ARMAR__:
      `// Datos de content.json (generado por npm run render)\nconst CONTENIDO = ${JSON.stringify(content, null, 2)};\n\n` +
      leer("src/armar_respuesta.js"),
  };
  // Se reemplaza sobre el objeto ya parseado: JSON.stringify escapa comillas y saltos de línea.
  const reemplazar = (v) => {
    if (typeof v === "string") {
      const exacto = valores[v];
      if (exacto !== undefined) return exacto;
      return v.replace(PLACEHOLDER, (m) => {
        if (!(m in valores)) throw new Error(`Placeholder desconocido en flow.template.json: ${m}`);
        return valores[m];
      });
    }
    if (Array.isArray(v)) return v.map(reemplazar);
    if (v && typeof v === "object") return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, reemplazar(x)]));
    return v;
  };
  const template = JSON.parse(leer("flow.template.json"));
  return reemplazar(template);
}

/** Placeholders que quedaron sin reemplazar (tiene que dar []). */
export function placeholdersPendientes(flow) {
  return JSON.stringify(flow).match(PLACEHOLDER) || [];
}
