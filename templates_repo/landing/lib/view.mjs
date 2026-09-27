// Helpers puros para armar la página a partir de content.json (sin dependencias).
const COMPLETAR = "[COMPLETAR]";

export const DEFAULT_PRIMARIO = "#1f4e79";
export const DEFAULT_SECUNDARIO = "#f2b134";

export const isCompletar = (v) => v === COMPLETAR;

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

/** Link a WhatsApp; null si el número está sin completar. */
export function whatsappUrl(numero, mensaje) {
  if (!/^[0-9]{10,15}$/.test(numero || "")) return null;
  const texto = mensaje && !isCompletar(mensaje) ? `?text=${encodeURIComponent(mensaje)}` : "";
  return `https://wa.me/${numero}${texto}`;
}

/** Embed de Google Maps sin API key; null si falta la dirección. */
export function mapsEmbedUrl(direccion, localidad) {
  if (!direccion || isCompletar(direccion)) return null;
  const partes = [direccion, localidad && !isCompletar(localidad) ? localidad : "", "Argentina"].filter(Boolean);
  return `https://www.google.com/maps?q=${encodeURIComponent(partes.join(", "))}&output=embed`;
}

export function mapsLinkUrl(direccion, localidad) {
  const embed = mapsEmbedUrl(direccion, localidad);
  return embed ? embed.replace("&output=embed", "") : null;
}

/** Arma todo lo que necesita la página, con títulos por defecto para los textos opcionales. */
export function buildView(c) {
  const primario = accessiblePair(color(c.colores.primario, DEFAULT_PRIMARIO));
  const secundario = accessiblePair(color(c.colores.secundario, DEFAULT_SECUNDARIO));
  const t = c.textos;
  return {
    ...c,
    resenas: c.resenas || [],
    css: {
      "--primario": primario.fondo,
      "--secundario": secundario.fondo,
      "--sobre-primario": primario.texto,
      "--sobre-secundario": secundario.texto,
    },
    textos: {
      servicios_titulo: "Servicios",
      sobre_nosotros_titulo: "Sobre nosotros",
      resenas_titulo: "Reseñas",
      ubicacion_titulo: "Dónde estamos",
      ...t,
      parrafos: t.sobre_nosotros.split(/\n+/).map((p) => p.trim()).filter(Boolean),
    },
    wa: whatsappUrl(c.whatsapp, t.whatsapp_mensaje),
    mapa: mapsEmbedUrl(c.direccion, c.localidad),
    mapaLink: mapsLinkUrl(c.direccion, c.localidad),
  };
}
