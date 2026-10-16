// Carga y validación de content.json. Lo usan `npm run validate`, el build de Next y los tests.
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import Ajv from "ajv";

// npm corre los scripts (validate, build, test) con cwd = carpeta de la plantilla.
// No usamos import.meta.url porque el bundler de Next lo reescribe.
export const ROOT = process.cwd();
export const COMPLETAR = "[COMPLETAR]";

const schema = JSON.parse(readFileSync(path.join(ROOT, "schema.json"), "utf8"));
const ajv = new Ajv({ allErrors: true, strict: false });
const validateFn = ajv.compile(schema);

/**
 * Qué archivo se usa:
 *   1. CONTENT_PATH (variable de entorno), si está definida
 *   2. content.json en la raíz de la plantilla
 *   3. content.example.json (con aviso: sirve para desarrollo, no para un cliente)
 */
export function resolveContentPath(env = process.env) {
  if (env.CONTENT_PATH) {
    return { file: path.resolve(env.CONTENT_PATH), isExample: false };
  }
  const real = path.join(ROOT, "content.json");
  if (existsSync(real)) return { file: real, isExample: false };
  return { file: path.join(ROOT, "content.example.json"), isExample: true };
}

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
  enum: (e) => `tiene que ser uno de: ${e.params.allowedValues.join(", ")}`,
  minimum: (e) => `tiene que ser como mínimo ${e.params.limit}`,
  maximum: (e) => `tiene que ser como máximo ${e.params.limit}`,
  not: () => `no puede ser "${COMPLETAR}" (tiene que ser un texto real)`,
  anyOf: () => `valor inválido (ver formato en schema.json; se admite "${COMPLETAR}")`,
};

function formatError(e) {
  const donde = e.instancePath ? e.instancePath.slice(1).replaceAll("/", ".") : "(raíz)";
  const msg = MENSAJES[e.keyword] ? MENSAJES[e.keyword](e) : e.message;
  return `${donde}: ${msg}`;
}

/** Valida un objeto ya parseado. Devuelve { ok, errors: string[] } con mensajes en castellano. */
export function validateContent(data) {
  if (validateFn(data)) return { ok: true, errors: [] };
  const errors = [];
  for (const e of validateFn.errors) {
    // Los sub-errores de anyOf (pattern/const) repiten lo mismo: dejamos solo el resumen.
    if (e.schemaPath.includes("/anyOf/")) continue;
    const line = formatError(e);
    if (!errors.includes(line)) errors.push(line);
  }
  return { ok: false, errors };
}

/** Lee, parsea y valida. Tira un Error con mensaje entendible si algo falla. */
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
  if (!ok) {
    throw new Error(`${nombre} no cumple schema.json:\n  - ${errors.join("\n  - ")}`);
  }
  return { data, file, isExample };
}

/** Lista de rutas (a.b.0.c) con "[COMPLETAR]", para avisarle a Ulises. */
export function findCompletar(value, prefix = "") {
  if (value === COMPLETAR) return [prefix || "(raíz)"];
  if (value && typeof value === "object") {
    return Object.entries(value).flatMap(([k, v]) => findCompletar(v, prefix ? `${prefix}.${k}` : k));
  }
  return [];
}
