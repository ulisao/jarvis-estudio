import React from "react";
import { FUENTE } from "./tokens";

/**
 * Firma de la marca (DESIGN.md): dentro de un título, 1–3 palabras entre asteriscos
 * (`Tu negocio cierra, *las consultas no.*`) van en Instrument Serif itálica, un poco más grandes.
 * El énfasis puede cruzar un salto de línea: se lleva el estado de una línea a la otra.
 */
export type Segmento = { texto: string; enfasis: boolean };

export function segmentarEnfasis(lineas: string[]): Segmento[][] {
  let dentro = false;
  return lineas.map((linea) => {
    const segs: Segmento[] = [];
    let actual = "";
    for (const c of linea) {
      if (c === "*") {
        if (actual) segs.push({ texto: actual, enfasis: dentro });
        actual = "";
        dentro = !dentro;
      } else {
        actual += c;
      }
    }
    if (actual) segs.push({ texto: actual, enfasis: dentro });
    return segs;
  });
}

export const LineaConEnfasis: React.FC<{ segmentos: Segmento[] }> = ({ segmentos }) => (
  <>
    {segmentos.map((s, i) =>
      s.enfasis ? (
        <span
          key={i}
          style={{ fontFamily: FUENTE.serif, fontStyle: "italic", fontWeight: 400, fontSize: "1.08em", letterSpacing: "-0.01em" }}
        >
          {s.texto}
        </span>
      ) : (
        <React.Fragment key={i}>{s.texto}</React.Fragment>
      ),
    )}
  </>
);

/** El texto sin asteriscos (para medir o para lectores). */
export const sinAsteriscos = (t: string) => t.replace(/\*/g, "");
