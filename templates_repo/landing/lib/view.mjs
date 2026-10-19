// Helpers puros para armar la página a partir de content.json (sin dependencias).
import { FRASE_MAX, PRIORIDAD_DEFAULT, PRIORIDAD_TEMA, SERVICIOS_CON_FOTO, ordenar, repartirFotos } from "./composicion.mjs";
import {
  ICONOS_POR_RUBRO,
  SUPERFICIES,
  SUPERFICIES_TEMA,
  fotosDeRubro,
  resolveDiseno,
  resolveRubro,
} from "./diseno.mjs";

const COMPLETAR = "[COMPLETAR]";

export const DEFAULT_PRIMARIO = "#1f4e79";
export const DEFAULT_SECUNDARIO = "#f2b134";

export const isCompletar = (v) => v === COMPLETAR;

/** Modo limpio: el texto si es real; "" si falta, está vacío o es [COMPLETAR]. */
export const limpio = (v) => (typeof v === "string" && v.trim() && !isCompletar(v) ? v : "");

export function color(value, fallback) {
  return /^#[0-9a-fA-F]{6}$/.test(value || "") ? value : fallback;
}

function luminance(hex) {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrastRatio(a, b) {
  const [l1, l2] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (l1 + 0.05) / (l2 + 0.05);
}

/** Texto blanco o casi negro, el que contraste más sobre el fondo dado. */
export function textOn(bg) {
  return contrastRatio(bg, "#ffffff") >= contrastRatio(bg, "#111111") ? "#ffffff" : "#111111";
}

function darken(hex, factor) {
  const ch = [1, 3, 5].map((i) => Math.round(parseInt(hex.slice(i, i + 2), 16) * factor));
  return `#${ch.map((c) => c.toString(16).padStart(2, "0")).join("")}`;
}

/**
 * Fondo + color de texto con contraste AA (4.5:1). Los tonos medios (ej. #777777) no llegan
 * ni con blanco ni con negro: se oscurecen de a poco hasta que el texto blanco cumpla.
 */
export function accessiblePair(bg) {
  let fondo = bg;
  for (let i = 0; i < 20 && contrastRatio(fondo, textOn(fondo)) < 4.5; i++) {
    fondo = darken(fondo, 0.92);
  }
  return { fondo, texto: textOn(fondo) };
}

function lighten(hex, factor) {
  const ch = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16);
    return Math.round(c + (255 - c) * factor);
  });
  return `#${ch.map((c) => c.toString(16).padStart(2, "0")).join("")}`;
}

/** Color de acento legible (AA 4.5:1) como texto sobre `bg`: oscurece sobre fondos claros, aclara sobre oscuros. */
export function ensureContrast(hex, bg) {
  const fondoOscuro = luminance(bg) < 0.2;
  let c = hex;
  for (let i = 0; i < 30 && contrastRatio(c, bg) < 4.5; i++) {
    c = fondoOscuro ? lighten(c, 0.15) : darken(c, 0.9);
  }
  return c;
}

/** Link a WhatsApp; null si el número está sin completar. */
export function whatsappUrl(numero, mensaje) {
  if (!/^[0-9]{10,15}$/.test(numero || "")) return null;
  const texto = limpio(mensaje) ? `?text=${encodeURIComponent(mensaje)}` : "";
  return `https://wa.me/${numero}${texto}`;
}

/** Embed de Google Maps sin API key; null si falta la dirección. */
export function mapsEmbedUrl(direccion, localidad) {
  if (!limpio(direccion)) return null;
  const partes = [direccion, limpio(localidad), "Argentina"].filter(Boolean);
  return `https://www.google.com/maps?q=${encodeURIComponent(partes.join(", "))}&output=embed`;
}

export function mapsLinkUrl(direccion, localidad) {
  const embed = mapsEmbedUrl(direccion, localidad);
  return embed ? embed.replace("&output=embed", "") : null;
}

/** Superficies del tema `color`: tintes claros del color secundario (siempre claros: texto oscuro con AA). */
function superficieColor(secundario) {
  const base = SUPERFICIES_TEMA.color;
  return { ...base, fondo: lighten(secundario, 0.9), alt: lighten(secundario, 0.78) };
}

/** Título y meta del <head>, sin [COMPLETAR] (se omite lo que falte). */
export function tituloMeta(v) {
  const title = [v.nombre, v.rubro].filter(Boolean).join(" | ") || "Sitio en preparación";
  const description = [v.eslogan, v.ubicacionTexto].filter(Boolean).join(". ");
  return { title, description };
}

/**
 * Arma todo lo que necesita la página, con títulos por defecto para los textos opcionales.
 * Modo limpio: lo que quedó en [COMPLETAR] no llega a los componentes (campo omitido, bloque vacío apagado).
 */
export function buildView(c) {
  const primario = accessiblePair(color(c.colores.primario, DEFAULT_PRIMARIO));
  const secundarioBase = color(c.colores.secundario, DEFAULT_SECUNDARIO);
  const secundario = accessiblePair(secundarioBase);
  const t = c.textos;
  const rubroKey = resolveRubro(c.rubro);
  const diseno = resolveDiseno(c.diseno, rubroKey);
  const sup = diseno.estilo
    ? SUPERFICIES[diseno.estilo]
    : diseno.tema === "color"
      ? superficieColor(secundario.fondo)
      : SUPERFICIES_TEMA[diseno.tema];
  // Acento para texto/íconos sobre las superficies (AA contra fondo, fondo alterno y tarjeta).
  const base = luminance(sup.fondo) < 0.2 ? secundarioBase : primario.fondo;
  const acento = [sup.fondo, sup.alt, sup.tarjeta].reduce((a, fondo) => ensureContrast(a, fondo), base);
  const stock = fotosDeRubro(rubroKey, c.rubro);

  const textos = { ...DEFAULTS_TEXTOS };
  for (const [k, val] of Object.entries(t)) if (limpio(val)) textos[k] = val;
  const parrafos = limpio(t.sobre_nosotros).split(/\n+/).map((p) => p.trim()).filter(Boolean);

  const servicios = c.servicios
    .filter((s) => limpio(s.titulo))
    .map((s) => {
      const out = { titulo: s.titulo, descripcion: limpio(s.descripcion) };
      if (limpio(s.precio)) out.precio = s.precio;
      return out;
    });
  const horarios = c.horarios.filter((h) => limpio(h.dias) && limpio(h.horas));
  const direccion = limpio(c.direccion);
  const localidad = limpio(c.localidad);
  const ubicacionTexto = [direccion, localidad].filter(Boolean).join(", ");
  const resenas = (c.resenas || []).map((r) => ({ estrellas: 5, ...r }));
  const instagram = /^[A-Za-z0-9._]{1,30}$/.test(c.instagram || "") ? c.instagram : "";
  const igUrl = instagram ? `https://instagram.com/${instagram}` : null;
  const wa = whatsappUrl(c.whatsapp, t.whatsapp_mensaje);
  const mapaLink = mapsLinkUrl(direccion, localidad);
  const frase = limpio(t.frase).trim().slice(0, FRASE_MAX);

  // Pool de fotos: las propias (galeria, la primera es el hero) o las de stock del rubro. `galeria: []` = sin fotos
  // propias ni galería: solo el hero de stock. Se reparten sin repetir entre hero, banda, nosotros, servicios y galería.
  const pool = Array.isArray(c.galeria)
    ? c.galeria.length > 0
      ? c.galeria
      : [stock.hero]
    : [stock.hero, ...stock.galeria];
  const normal = pool.map((g, i) => ({ ...(i === 0 ? { width: 1600, height: 900 } : { width: 800, height: 600 }), ...g }));
  const reparto = repartirFotos(normal, {
    banda: true,
    nosotros: parrafos.length > 0,
    servicios: SERVICIOS_CON_FOTO.includes(diseno.servicios) ? servicios.length : 0,
    parcial: diseno.servicios !== "tarjetas_foto",
    prioridad: PRIORIDAD_TEMA[diseno.tema] || PRIORIDAD_DEFAULT,
  });
  const heroImg = { ...reparto.hero, alt: "", width: 1600, height: 900 };
  const serviciosFinal = servicios.map((s, i) => (reparto.servicios[i] ? { ...s, foto: reparto.servicios[i] } : s));
  const galeriaFinal = reparto.galeria;
  const hayCta = Boolean(wa || igUrl || mapaLink);
  const existe = {
    manifiesto: Boolean(frase),
    servicios: servicios.length > 0,
    banda: Boolean(reparto.banda),
    galeria: galeriaFinal.length > 0,
    nosotros: parrafos.length > 0,
    resenas: resenas.length > 0,
    // Solo la ciudad no alcanza para una sección: con ella sola se integra al CTA final.
    ubicacion: Boolean(direccion) || horarios.length > 0,
    cta: hayCta,
  };
  const orden = ordenar(diseno.tema, existe);

  const { colores: _colores, ...resto } = c;
  return {
    ...resto,
    nombre: limpio(c.nombre),
    rubro: limpio(c.rubro),
    eslogan: limpio(c.eslogan),
    direccion,
    localidad,
    ubicacionTexto,
    whatsapp: limpio(c.whatsapp),
    horarios,
    servicios: serviciosFinal,
    instagram,
    igUrl,
    rubroKey,
    diseno,
    superficie: sup,
    galeria: galeriaFinal,
    heroImg,
    iconos: ICONOS_POR_RUBRO[rubroKey],
    resenas,
    secciones: { ...existe, horarios: horarios.length > 0 },
    orden,
    fotos: { hero: heroImg, banda: reparto.banda, nosotros: reparto.nosotros },
    css: {
      "--primario": primario.fondo,
      "--secundario": secundario.fondo,
      "--sobre-primario": primario.texto,
      "--sobre-secundario": secundario.texto,
      "--acento": acento,
      "--fondo": sup.fondo,
      "--fondo-alt": sup.alt,
      "--tarjeta": sup.tarjeta,
      "--texto": sup.texto,
      "--texto-suave": sup.suave,
    },
    textos: { ...textos, parrafos, frase },
    wa,
    mapa: mapsEmbedUrl(direccion, localidad),
    mapaLink,
  };
}

const DEFAULTS_TEXTOS = {
  hero_subtitulo: "",
  cta: "Escribinos por WhatsApp",
  servicios_titulo: "Servicios",
  sobre_nosotros_titulo: "Sobre nosotros",
  resenas_titulo: "Reseñas",
  ubicacion_titulo: "Dónde estamos",
  galeria_titulo: "Un vistazo",
  cta_titulo: "Te esperamos",
};
