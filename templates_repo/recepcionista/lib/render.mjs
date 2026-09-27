// Validación de content.json y armado de dist/assistant.json (asistente de Vapi del cliente)
// a partir de assistant.template.json + prompt.template.md.
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import Ajv from "ajv";

export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
export const COMPLETAR = "[COMPLETAR]";
export const CIERRE_POR_DEFECTO = "¿En qué te puedo ayudar?";
export const VOZ_POR_DEFECTO = { proveedor: "azure", id: "es-AR-ElenaNeural" };
const PLACEHOLDER = /\$\{([A-Z_]+)\}/g;
const MAX_NOMBRE_VAPI = 40;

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
  enum: (e) => `tiene que ser uno de ${e.params.allowedValues.join(", ")}`,
  pattern: () => "no tiene el formato esperado",
  minimum: (e) => `tiene que ser como mínimo ${e.params.limit}`,
  maximum: (e) => `puede ser como máximo ${e.params.limit}`,
  not: () => `no admite "${COMPLETAR}" (si no se sabe, omitir el campo)`,
  anyOf: (e) =>
    e.instancePath === "/derivar_a"
      ? "tiene que tener al menos uno de whatsapp, telefono o email"
      : `valor inválido (ver formato en schema.json; se admite "${COMPLETAR}")`,
  oneOf: () => '{"toma_turnos": false} o {"toma_turnos": true, "franjas": [...]} (ver schema.json)',
};

/** Valida un objeto ya parseado. Devuelve { ok, errors: string[] } con mensajes en castellano. */
export function validateContent(data) {
  if (validateFn(data)) return { ok: true, errors: [] };
  const errors = [];
  for (const e of validateFn.errors) {
    // anyOf/oneOf: alcanza con el resumen (los errores de cada rama confunden).
    if (/\/(anyOf|oneOf)\//.test(e.schemaPath)) continue;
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

const real = (v) => typeof v === "string" && v !== COMPLETAR;
const oNoCargado = (v) => (real(v) ? v : "(no está cargado)");

/** 5493472123456 -> "3472123456" (como se dicta en Argentina); otros números, tal cual. */
export function numeroParaDictar(digitos) {
  return digitos.startsWith("549") ? digitos.slice(3) : digitos;
}

/** Nombre del comercio para decir en voz alta (sin "[COMPLETAR]"). */
function nombreHablado(c) {
  return real(c.nombre) ? c.nombre : "este comercio";
}

export function primerMensaje(c) {
  const cierre = c.saludo || CIERRE_POR_DEFECTO;
  return `Hola, soy el asistente automático de ${nombreHablado(c)}. Esta conversación puede quedar grabada. ${cierre}`;
}

function bloqueDatos(c) {
  const lineas = [
    `- Nombre: ${nombreHablado(c)}`,
    `- Rubro: ${oNoCargado(c.rubro)}`,
    `- Dirección: ${real(c.direccion) ? `${c.direccion}${real(c.localidad) ? `, ${c.localidad}` : ""}` : "(no está cargada)"}`,
    `- WhatsApp del comercio: ${real(c.whatsapp) ? numeroParaDictar(c.whatsapp) : "(no está cargado)"}`,
    "- Horarios de atención:",
    ...c.horarios.map((h) => `  - ${oNoCargado(h.dias)}: ${oNoCargado(h.horas)}`),
  ];
  if (real(c.eslogan)) lineas.push(`- Lema: ${c.eslogan}`);
  lineas.push('Si algo figura "(no está cargado)", no lo sabés: decí que lo confirma el comercio.');
  return lineas.join("\n");
}

function bloqueServicios(c) {
  const lineas = c.servicios.map((s) => {
    const precio = s.precio ? ` Precio: ${s.precio}.` : " Precio: no está cargado (lo confirma el comercio).";
    return `- ${oNoCargado(s.titulo)}: ${oNoCargado(s.descripcion).replace(/[.\s]+$/, "")}.${precio}`;
  });
  return lineas.join("\n");
}

function bloqueFaqs(c) {
  const conRespuesta = c.faqs.filter((f) => real(f.pregunta) && real(f.respuesta));
  const sinRespuesta = c.faqs.filter((f) => real(f.pregunta) && !real(f.respuesta));
  const lineas = conRespuesta.map((f) => `- P: ${f.pregunta}\n  R: ${f.respuesta}`);
  if (!lineas.length) lineas.push("- No hay preguntas frecuentes cargadas.");
  if (sinRespuesta.length) {
    lineas.push(
      "Estas preguntas no tienen respuesta cargada; si te las hacen, decí que lo confirma el comercio y pasá el contacto:",
      ...sinRespuesta.map((f) => `- ${f.pregunta}`),
    );
  }
  return lineas.join("\n");
}

function bloqueAgenda(c) {
  const a = c.agenda;
  if (!a.toma_turnos) {
    return "El comercio no trabaja con turnos: se atiende por orden de llegada en los horarios de atención. No tomes ni prometas turnos.";
  }
  const lineas = ["El comercio da turnos en estas franjas:", ...a.franjas.map((f) => `- ${oNoCargado(f.dias)}: ${oNoCargado(f.horas)}`)];
  if (a.duracion_minutos) lineas.push(`Cada turno dura unos ${a.duracion_minutos} minutos.`);
  if (real(a.indicaciones)) lineas.push(`Indicaciones para el turno: ${a.indicaciones}`);
  lineas.push(
    "No podés ver qué turnos están libres ni reservarlos. Si la persona quiere un turno: preguntale nombre, qué servicio y qué día y franja prefiere, repetíselo en una frase, y decile que el turno queda confirmado solo cuando se lo confirme el comercio por el contacto de la sección \"Derivar a una persona\" (pasáselo).",
  );
  return lineas.join("\n");
}

/** Contactos reales de derivar_a (y el WhatsApp del comercio como último recurso). */
export function contactos(c) {
  const d = c.derivar_a;
  const out = [];
  if (real(d.whatsapp)) out.push(`WhatsApp ${numeroParaDictar(d.whatsapp)}`);
  if (real(d.telefono)) out.push(`teléfono ${d.telefono}`);
  if (real(d.email)) out.push(`email ${d.email}`);
  if (!out.length && real(c.whatsapp)) out.push(`WhatsApp del comercio ${numeroParaDictar(c.whatsapp)}`);
  return out;
}

function bloqueDerivacion(c) {
  const quien = real(c.derivar_a.nombre) ? c.derivar_a.nombre : "el dueño o encargado";
  const lista = contactos(c);
  if (!lista.length) {
    return "No hay un contacto cargado. Si la persona quiere hablar con alguien o preguntar algo que no sabés, decile que se comunique con el comercio por los medios que figuran en la página web.";
  }
  return [
    `Contacto de ${quien}: ${lista.join("; ")}.`,
    "Si la persona quiere hablar con alguien, confirmar un turno o preguntar algo que no está en este mensaje, pasale ese contacto (priorizá el WhatsApp si está) y decile que ahí le responden. Vos no podés avisarle a nadie ni pasar la llamada.",
  ].join("\n");
}

/** Reemplaza ${X} con values en un solo paso (lo insertado no se vuelve a procesar). */
function sustituir(texto, values, origen) {
  return texto.replace(PLACEHOLDER, (m, nombre) => {
    if (!(nombre in values)) throw new Error(`Placeholder desconocido en ${origen}: ${m}`);
    return values[nombre];
  });
}

/** System prompt del asistente, ya con los datos del comercio. */
export function renderPrompt(c) {
  const values = {
    NOMBRE: nombreHablado(c),
    RUBRO: oNoCargado(c.rubro),
    LOCALIDAD: oNoCargado(c.localidad),
    DATOS: bloqueDatos(c),
    SERVICIOS: bloqueServicios(c),
    FAQS: bloqueFaqs(c),
    AGENDA: bloqueAgenda(c),
    DERIVACION: bloqueDerivacion(c),
  };
  return sustituir(leer("prompt.template.md"), values, "prompt.template.md").trim();
}

/** Arma el asistente (objeto listo para POST /assistant de Vapi) a partir de content.json ya validado. */
export function renderAssistant(c) {
  const voz = c.voz || VOZ_POR_DEFECTO;
  const values = {
    NOMBRE_ASISTENTE: `Recepcionista ${nombreHablado(c)}`.slice(0, MAX_NOMBRE_VAPI).trim(),
    PRIMER_MENSAJE: primerMensaje(c),
    SYSTEM_PROMPT: renderPrompt(c),
    VOZ_PROVEEDOR: voz.proveedor,
    VOZ_ID: voz.id,
    MENSAJE_FINAL: `Gracias por comunicarte con ${nombreHablado(c)}. ¡Que tengas un buen día!`,
  };
  const reemplazar = (v) => {
    if (typeof v === "string") return sustituir(v, values, "assistant.template.json");
    if (Array.isArray(v)) return v.map(reemplazar);
    if (v && typeof v === "object") return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, reemplazar(x)]));
    return v;
  };
  return reemplazar(JSON.parse(leer("assistant.template.json")));
}

/** Placeholders ${...} que quedaron sin reemplazar (tiene que dar []). */
export function placeholdersPendientes(assistant) {
  return JSON.stringify(assistant).match(PLACEHOLDER) || [];
}
