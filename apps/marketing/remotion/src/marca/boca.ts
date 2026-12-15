// Qué boca dibujar en cada momento según los tiempos de la voz (sin dependencias: se testea con node).

type Palabra = { w: string; t: number };

const PAUSA_S = 0.32; // más que esto entre palabras: boca cerrada
const CICLO = ["abierta", "media", "cerrada", "media"] as const;

/** Qué boca va en el segundo `t` según las palabras de la voz. */
export function bocaEn(palabras: Palabra[], t: number, fps: number): "cerrada" | "media" | "abierta" {
  let i = -1;
  for (let k = 0; k < palabras.length; k++) if (palabras[k].t <= t) i = k;
  if (i < 0) return "cerrada";
  const fin = palabras[i + 1]?.t ?? palabras[i].t + 0.45;
  if (fin - palabras[i].t > PAUSA_S + 0.25 && t > palabras[i].t + 0.08 * Math.max(1, palabras[i].w.length)) return "cerrada";
  if (t >= fin) return "cerrada";
  const paso = Math.floor((t - palabras[i].t) * fps / 3) + i; // cambia cada 3 cuadros (~10 por segundo)
  return CICLO[paso % CICLO.length];
}

