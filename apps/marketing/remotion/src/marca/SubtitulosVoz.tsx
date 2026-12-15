import React from "react";
import { useCurrentFrame, useVideoConfig } from "remotion";
import type { Audio } from "../guion/tipos";
import { useEscena } from "./contexto";
import { COLOR, FUENTE, textoAcento } from "./tokens";

const MAX_PALABRAS = 4;

/** Groups the narration words into short caption chunks (break on punctuation or every 4 words). */
export function agrupar(palabras: Audio["palabras"]): { desde: number; palabras: Audio["palabras"] }[] {
  const grupos: { desde: number; palabras: Audio["palabras"] }[] = [];
  let actual: Audio["palabras"] = [];
  for (const p of palabras) {
    actual.push(p);
    if (actual.length >= MAX_PALABRAS || /[.,;:!?…]$/.test(p.w)) {
      grupos.push({ desde: actual[0].t, palabras: actual });
      actual = [];
    }
  }
  if (actual.length) grupos.push({ desde: actual[0].t, palabras: actual });
  return grupos;
}

/**
 * Reel with voice: the caption follows the narration and lights up the word being said.
 * `ocultar`: frame ranges [from, to) of scenes whose on-screen text already says what the voice says
 * (decided in Python, `audio.sin_subtitulos`): no caption there.
 */
export const SubtitulosVoz: React.FC<{ audio: Audio; ocultar?: [number, number][] }> = ({ audio, ocultar = [] }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const { layout } = useEscena();
  const t = frame / fps;
  const oculto = (f: number) => ocultar.some(([a, b]) => f >= a && f < b);
  if (oculto(frame)) return null;
  const grupos = agrupar(audio.palabras.filter((p) => !oculto(Math.round(p.t * fps))));
  let idx = -1;
  for (let i = 0; i < grupos.length; i++) if (grupos[i].desde <= t) idx = i;
  if (idx < 0) return null;
  const grupo = grupos[idx];
  const ultima = grupo.palabras[grupo.palabras.length - 1];
  const siguiente = grupos[idx + 1]?.desde ?? ultima.t + 1.2;
  if (t > Math.min(siguiente, ultima.t + 1.5)) return null;
  return (
    <div
      style={{
        position: "absolute",
        left: layout.margen,
        right: layout.margen,
        bottom: layout.alto - layout.subtitulosBottom,
        display: "flex",
        justifyContent: "center",
      }}
    >
      <div
        style={{
          padding: "18px 32px",
          borderRadius: 28,
          background: "rgba(9,9,12,0.72)",
          fontFamily: FUENTE.sans,
          fontWeight: 600,
          fontSize: 58,
          lineHeight: 1.15,
          letterSpacing: "-0.02em",
          textAlign: "center",
          color: COLOR.titulo,
        }}
      >
        {grupo.palabras.map((p, i) => {
          const dicha = p.t <= t;
          const actual = dicha && (grupo.palabras[i + 1]?.t ?? Infinity) > t;
          return (
            <span key={i} style={{ marginRight: i < grupo.palabras.length - 1 ? "0.28em" : 0, opacity: dicha ? 1 : 0.45, ...(actual ? textoAcento : {}) }}>
              {p.w}
            </span>
          );
        })}
      </div>
    </div>
  );
};
