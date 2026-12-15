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


/** Pestañeo: cada 2,6 a 4,6 s (variación fija por número de parpadeo), dura 3 cuadros. */
export function pestanea(frame: number, fps: number): boolean {
  let inicio = Math.round(fps * 1.2);
  for (let n = 0; inicio <= frame; n++) {
    if (frame < inicio + 3) return true;
    inicio += Math.round(fps * (2.6 + ((n * 7919) % 20) / 10));
  }
  return false;
}
