// Approximate sans metrics (calibrated for Geist 600; Instrument Sans 500 is narrower, so it stays safe) (em) so big titles can be broken into lines
// and sized before rendering. Deliberately a little conservative.
const ESTRECHOS = new Set("ilj.,;:!'|".split(""));
const SEMI = new Set("tfrI¿?-()".split(""));
const ANCHOS = new Set("mwMW".split(""));

function anchoCaracter(c: string): number {
  if (c === "*") return 0; // marca de énfasis (serif), no se dibuja
  if (c === " ") return 0.27;
  if (ESTRECHOS.has(c)) return 0.28;
  if (SEMI.has(c)) return 0.4;
  if (ANCHOS.has(c)) return 0.88;
  if (/[A-ZÁÉÍÓÚÑ]/.test(c)) return 0.66;
  if (/[0-9]/.test(c)) return 0.6;
  return 0.57;
}

/**
 * The orb dot is a period: it replaces a trailing "." and is never added after
 * "?", "!" or any other character.
 */
export function puntoOrbe(titulo: string): { texto: string; orbe: boolean } {
  const t = titulo.trimEnd();
  if (t.endsWith(".")) return { texto: t.slice(0, -1), orbe: true };
  return { texto: t, orbe: false };
}

export function anchoEm(texto: string, tracking: number): number {
  let w = 0;
  for (const c of texto) w += anchoCaracter(c) + tracking;
  return w;
}

export function partirEnLineas(
  texto: string,
  anchoMaxEm: number,
  tracking: number,
): string[] | null {
  const palabras = texto.split(/\s+/).filter(Boolean);
  const lineas: string[] = [];
  let actual = "";
  for (const p of palabras) {
    const prueba = actual ? `${actual} ${p}` : p;
    if (anchoEm(prueba, tracking) <= anchoMaxEm) {
      actual = prueba;
    } else {
      if (!actual) return null; // a single word does not fit
      lineas.push(actual);
      actual = p;
      if (anchoEm(p, tracking) > anchoMaxEm) return null;
    }
  }
  if (actual) lineas.push(actual);
  return lineas;
}

export type TituloAjustado = { lineas: string[]; size: number };

/**
 * Largest size (step 4px) <= topes such that the title fits in maxLineas lines
 * of anchoPx. Short one-line words may grow up to `maxUnaLinea`.
 */
export function ajustarTitulo(
  texto: string,
  opts: {
    anchoPx: number;
    tracking: number;
    maxLineas: number;
    maxSize: number;
    maxUnaLinea?: number;
    minSize: number;
  },
): TituloAjustado {
  const tope = Math.max(opts.maxSize, opts.maxUnaLinea ?? 0);
  for (let size = tope; size >= opts.minSize; size -= 4) {
    const lineas = partirEnLineas(texto, opts.anchoPx / size, opts.tracking);
    if (!lineas || lineas.length > opts.maxLineas) continue;
    if (lineas.length > 1 && size > opts.maxSize) continue;
    return { lineas, size };
  }
  const lineas = partirEnLineas(texto, opts.anchoPx / opts.minSize, opts.tracking) ?? [texto];
  return { lineas, size: opts.minSize };
}

/**
 * Largest size (step 2px) such that the title fits both the width and a box of
 * `alto` px (like the browser-fitted titles of the approved renders).
 */
export function ajustarTituloEnCaja(
  texto: string,
  opts: {
    anchoPx: number;
    alto: number;
    tracking: number;
    lineHeight: number;
    maxSize: number;
    minSize: number;
  },
): TituloAjustado {
  for (let size = opts.maxSize; size >= opts.minSize; size -= 2) {
    const lineas = partirEnLineas(texto, opts.anchoPx / size, opts.tracking);
    if (lineas && lineas.length * size * opts.lineHeight <= opts.alto) return { lineas, size };
  }
  const lineas = partirEnLineas(texto, opts.anchoPx / opts.minSize, opts.tracking) ?? [texto];
  return { lineas, size: opts.minSize };
}
