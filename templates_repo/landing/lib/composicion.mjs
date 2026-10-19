// Composición por tema (Fase 7): qué secciones lleva cada tema, en qué orden, y cómo se reparten las fotos.
// Puro, sin dependencias. view.mjs lo usa para armar `v.orden` y `v.fotos`; page.js solo recorre `v.orden`.

/** Secciones que se ordenan por tema. El hero va siempre primero y el footer siempre al final. */
export const SECCIONES = ["manifiesto", "servicios", "banda", "galeria", "nosotros", "resenas", "ubicacion", "cta"];

/**
 * Orden de cada tema (inspo/ESTILOS.md). Una sección que no tiene datos o fotos se omite sin dejar hueco.
 * - editorial: aire y foto grande: manifiesto, servicios alternados, banda, nosotros con foto.
 * - oscuro: producto en tarjetas con foto, banda con la frase, galería y CTA fuerte.
 * - calido: historia primero (nosotros con foto), después la banda y la galería.
 * - color: bloques de color alternados con foto, manifiesto como cinta de color.
 * - profesional: servicios con íconos, equipo/nosotros y recién después las fotos.
 * - tipografico: nombre gigante, lista con foto, manifiesto, fotos apiladas grandes.
 */
export const ORDEN_TEMA = {
  editorial: ["manifiesto", "servicios", "banda", "nosotros", "galeria", "resenas", "ubicacion", "cta"],
  oscuro: ["servicios", "banda", "galeria", "nosotros", "resenas", "ubicacion", "cta"],
  calido: ["manifiesto", "servicios", "nosotros", "banda", "galeria", "resenas", "ubicacion", "cta"],
  color: ["servicios", "manifiesto", "banda", "nosotros", "galeria", "resenas", "ubicacion", "cta"],
  profesional: ["servicios", "nosotros", "galeria", "banda", "resenas", "ubicacion", "cta"],
  tipografico: ["servicios", "manifiesto", "galeria", "nosotros", "banda", "resenas", "ubicacion", "cta"],
};

export const FRASE_MAX = 160;

/** Los servicios con foto: `lista` muestra miniatura; alternado y tarjetas_foto, la foto grande. */
export const SERVICIOS_CON_FOTO = ["lista", "alternado", "tarjetas_foto"];

/** Una galería de una sola foto sobrante queda como un parche: se descarta (la foto no se repite en otro lado). */
export const GALERIA_MIN = 2;

/**
 * A quién le toca primero cada foto cuando no alcanzan para todos (hero siempre primero). Lo que no se pide
 * en la lista de un tema no recibe foto. Por defecto: banda, servicios y recién después "Sobre nosotros".
 * Tarjetas de servicio con foto necesitan que todas la tengan (un grid con una tarjeta pelada queda roto), así
 * que en oscuro y cálido los servicios van antes.
 */
export const PRIORIDAD_TEMA = {
  oscuro: ["servicios", "banda", "nosotros"],
  calido: ["servicios", "nosotros", "banda"],
};
export const PRIORIDAD_DEFAULT = ["banda", "servicios", "nosotros"];

/**
 * Reparte un pool de fotos sin repetir ninguna. `pool[0]` es el hero. El resto va, según `prioridad`, a la banda,
 * a "Sobre nosotros" y a los servicios; lo que sobra es la galería. Los servicios reciben foto todos, o (si
 * `parcial`) los primeros cuando hay al menos 2; si no, ninguno. Una sección sin foto degrada (nunca se repite una).
 */
export function repartirFotos(pool, { banda = false, nosotros = false, servicios = 0, parcial = true, prioridad = PRIORIDAD_DEFAULT } = {}) {
  const [hero = null, ...resto] = pool;
  const out = { hero, banda: null, nosotros: null, servicios: Array.from({ length: servicios }, () => null), galeria: [] };
  for (const id of prioridad) {
    if (id === "banda" && banda && resto.length) out.banda = resto.shift();
    else if (id === "nosotros" && nosotros && resto.length) out.nosotros = resto.shift();
    else if (id === "servicios" && servicios > 0) {
      let n = Math.min(servicios, resto.length);
      if (n < servicios && (!parcial || n < 2)) n = 0;
      resto.splice(0, n).forEach((f, i) => {
        out.servicios[i] = f;
      });
    }
  }
  out.galeria = resto.length >= GALERIA_MIN ? resto : [];
  return out;
}

/** Orden efectivo de un tema: solo las secciones que existen. */
export function ordenar(tema, existe) {
  return (ORDEN_TEMA[tema] || ORDEN_TEMA.profesional).filter((id) => existe[id]);
}
