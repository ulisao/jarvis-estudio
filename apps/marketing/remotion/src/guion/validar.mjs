import { existsSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import Ajv2020 from "ajv/dist/2020.js";
import addFormats from "ajv-formats";

const AQUI = dirname(fileURLToPath(import.meta.url));
const RAIZ = join(AQUI, "..", "..");
const SCHEMA = JSON.parse(readFileSync(join(RAIZ, "guion.schema.json"), "utf8"));

const ajv = new Ajv2020({ allErrors: true, discriminator: true, strict: false });
addFormats(ajv);
const validarSchema = ajv.compile(SCHEMA);

export const REEL_MIN_S = 15;
export const REEL_MAX_S = 60;
// Escenas animadas (estilo motion): solo en un reel.
export const SOLO_REEL = ["numero", "frase", "tarjeta", "barras", "comparacion", "chat", "pasos", "navegador", "lista", "presentador"];
export const CARRUSEL_MIN = 3;
export const CARRUSEL_MAX = 8;
export const HISTORIA_MIN = 1;
export const HISTORIA_MAX = 4;

function ruta(instancePath) {
  const partes = instancePath.split("/").filter(Boolean);
  if (partes.length === 0) return "guion";
  return partes
    .map((p, i) => (partes[i - 1] === "escenas" ? `escena ${Number(p) + 1}` : p))
    .filter((p) => p !== "escenas")
    .join(" > ");
}

function mensajeAjv(e) {
  const donde = ruta(e.instancePath);
  const p = e.params ?? {};
  switch (e.keyword) {
    case "maxLength":
      return `${donde}: texto demasiado largo (máximo ${p.limit} caracteres)`;
    case "minLength":
      return `${donde}: no puede estar vacío`;
    case "additionalProperties":
      return `${donde}: campo no permitido "${p.additionalProperty}"`;
    case "required":
      return `${donde}: falta el campo "${p.missingProperty}"`;
    case "pattern":
      return `${donde}: formato inválido (debe cumplir ${p.pattern})`;
    case "const":
      return `${donde}: debe ser ${JSON.stringify(p.allowedValue)}`;
    case "enum":
      return `${donde}: valor no permitido (válidos: ${p.allowedValues.join(", ")})`;
    case "discriminator":
      return `${donde}: componente desconocido o inválido (${e.message})`;
    case "anyOf":
      return `${donde}: necesita "imagen" o "titulo"`;
    case "oneOf":
      return `${donde}: debe tener exactamente uno de los campos alternativos (texto/items o imagen/video)`;
    case "minItems":
    case "maxItems":
      return `${donde}: debe tener entre 2 y 5 elementos (límite ${p.limit})`;
    case "minimum":
    case "maximum":
      return `${donde}: fuera de rango (${e.message})`;
    default:
      return `${donde}: ${e.message}`;
  }
}

function esReservado(ruta) {
  return /^grabacion\.(mp4|mov)$/.test(ruta);
}

/**
 * Names of the per-pieza screen recordings (`grabacion.mp4|mov`, 12.M3) a guion references.
 * The file lives in the pieza folder (`<MEDIA_ROOT>/marketing/<pieza>/`), one level above the
 * render folder (`.../<pieza>/<version>/`).
 * @param {unknown} guion
 * @returns {string[]}
 */
export function grabacionesReferidas(guion) {
  const nombres = new Set();
  const escenas = guion && typeof guion === "object" && Array.isArray(guion.escenas) ? guion.escenas : [];
  for (const e of escenas) {
    if (!e || typeof e !== "object") continue;
    for (const campo of ["imagen", "video"]) {
      if (typeof e[campo] === "string" && esReservado(e[campo])) nombres.add(e[campo]);
    }
  }
  return [...nombres];
}

/**
 * Error message when the guion references a screen recording the pieza folder doesn't have
 * (`carpeta` = `<media>/marketing/<pieza>/<version>`; the recording is one level up), else null.
 */
export function errorGrabacion(guion, carpeta) {
  const voz = guion && typeof guion === "object" ? guion.audio?.archivo : undefined;
  if (typeof voz === "string" && !existsSync(join(dirname(carpeta), voz)))
    return `la voz "${voz}" no existe en la carpeta de la pieza`;
  for (const nombre of grabacionesReferidas(guion)) {
    if (!existsSync(join(dirname(carpeta), nombre)))
      return `el asset "${nombre}" no existe: subí la grabación de esta pieza antes de generar`;
  }
  return null;
}

/**
 * Validates a guion against the JSON Schema plus the cross-field rules.
 * @param {unknown} guion
 * @param {{ publicDir?: string }} [opciones]
 * @returns {{ ok: boolean, errores: string[] }}
 */
export function validarGuion(guion, opciones = {}) {
  const publicDir = opciones.publicDir ?? join(RAIZ, "public");
  const errores = [];

  if (!validarSchema(guion)) {
    const vistos = new Set();
    for (const e of validarSchema.errors ?? []) {
      // The discriminator already reports the real cause; skip its noise.
      const m = mensajeAjv(e);
      if (!vistos.has(m)) {
        vistos.add(m);
        errores.push(m);
      }
    }
  }

  if (guion && typeof guion === "object" && Array.isArray(guion.escenas)) {
    const { formato, escenas } = guion;

    if (formato === "reel") {
      let total = 0;
      escenas.forEach((e, i) => {
        if (!e || typeof e !== "object") return;
        if (e.duracion_s === undefined)
          errores.push(`escena ${i + 1}: en un reel falta "duracion_s"`);
        // Con voz (audio) los subtítulos salen de la narración palabra por palabra.
        if (e.subtitulo === undefined && !guion.audio && !e.narracion)
          errores.push(`escena ${i + 1}: en un reel falta "subtitulo"`);
        if (typeof e.duracion_s === "number") total += e.duracion_s;
      });
      if (total < REEL_MIN_S || total > REEL_MAX_S)
        errores.push(
          `reel: la duración total es ${total} s y debe estar entre ${REEL_MIN_S} y ${REEL_MAX_S} s`,
        );
    } else if (formato === "carrusel") {
      escenas.forEach((e, i) => {
        if (!e || typeof e !== "object") return;
        for (const campo of ["duracion_s", "subtitulo", "narracion", "transicion"]) {
          if (e[campo] !== undefined)
            errores.push(`escena ${i + 1}: un carrusel no admite "${campo}"`);
        }
        if (SOLO_REEL.includes(e.componente))
          errores.push(`escena ${i + 1}: el componente "${e.componente}" es solo para reels`);
      });
      if (escenas.length < CARRUSEL_MIN || escenas.length > CARRUSEL_MAX)
        errores.push(
          `carrusel: tiene ${escenas.length} escenas y debe tener entre ${CARRUSEL_MIN} y ${CARRUSEL_MAX}`,
        );
    } else if (formato === "historia") {
      escenas.forEach((e, i) => {
        if (!e || typeof e !== "object") return;
        for (const campo of ["duracion_s", "subtitulo", "narracion", "transicion"]) {
          if (e[campo] !== undefined)
            errores.push(`escena ${i + 1}: una historia no admite "${campo}"`);
        }
        if (SOLO_REEL.includes(e.componente))
          errores.push(`escena ${i + 1}: el componente "${e.componente}" es solo para reels`);
      });
      if (escenas.length < HISTORIA_MIN || escenas.length > HISTORIA_MAX)
        errores.push(
          `historia: tiene ${escenas.length} escenas y debe tener entre ${HISTORIA_MIN} y ${HISTORIA_MAX}`,
        );
    }

    if (formato !== "reel" && guion.audio !== undefined) errores.push(`guion: solo un reel lleva "audio"`);
    if (formato !== "reel" && guion.concepto !== undefined) errores.push(`guion: solo un reel lleva "concepto"`);

    if (formato === "reel" || formato === "carrusel") {
      escenas.forEach((e, i) => {
        if (e && typeof e === "object" && e.sticker !== undefined)
          errores.push(`escena ${i + 1}: un ${formato} no admite "sticker"`);
      });
    }

    escenas.forEach((e, i) => {
      if (!e || typeof e !== "object") return;
      for (const campo of ["imagen", "video"]) {
        const valor = e[campo];
        if (typeof valor !== "string") continue;
        if (esReservado(valor)) continue;
        if (!/^assets\/trabajos\//.test(valor)) continue; // schema already complained
        if (!existsSync(join(publicDir, valor)))
          errores.push(`escena ${i + 1}: el asset "${valor}" no existe en public/`);
      }
    });
  }

  return { ok: errores.length === 0, errores };
}
