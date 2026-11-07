import type React from "react";

export const COLOR = {
  fondo: "#24213A",
  fondoAlt1: "#1B1A26",
  fondoAlt2: "#2B2440",
  titulo: "#DDD8D0",
  enfasis: "#F1EEE8",
  etiqueta: "rgba(221,216,208,0.75)",
  numero: "rgba(221,216,208,0.6)",
  linea: "rgba(221,216,208,0.16)",
  oscuro: "#221F33",
  cuerpo: "rgba(221,216,208,0.85)",
  tenue: "rgba(221,216,208,0.62)",
  marca: "rgba(221,216,208,0.35)",
} as const;

export const FUENTE = {
  sans: "Geist, system-ui, sans-serif",
  mono: '"Geist Mono", ui-monospace, monospace',
} as const;

export const MARGEN = 70;

/** Gradient used for accent text (list numbers, call to action). */
export const ACENTO = "linear-gradient(90deg, #A88CFF, #E59AD9 40%, #FF94C0 70%, #FFB47E)";

/** Gradient text: the clip makes the fill transparent. */
export const textoAcento: React.CSSProperties = {
  background: ACENTO,
  WebkitBackgroundClip: "text",
  backgroundClip: "text",
  color: "transparent",
  WebkitTextFillColor: "transparent",
};

export const GLOW = {
  violeta: "radial-gradient(circle, rgba(118,94,196,0.38) 0%, rgba(118,94,196,0) 65%)",
  ambar: "radial-gradient(circle, rgba(150,100,50,0.3) 0%, rgba(150,100,50,0) 65%)",
  teal: "radial-gradient(circle, rgba(60,120,120,0.4) 0%, rgba(60,120,120,0) 65%)",
  vino: "radial-gradient(circle, rgba(140,52,80,0.42) 0%, rgba(140,52,80,0) 65%)",
} as const;

export const ORBE = {
  conico:
    "conic-gradient(from 0deg, #E59AD9, #FF94C0 16%, #FFB47E 32%, #CFDDA2 42%, #8FE6F2 54%, #9CB8FF 68%, #A88CFF 82%, #E59AD9)",
  sombra: "drop-shadow(0 0 22px rgba(170,140,255,0.75))",
  mascaraAnillo: "radial-gradient(farthest-side, transparent 58%, #000 60%)",
} as const;

export const PILDORA = {
  fondo: "rgba(255,255,255,0.08)",
  borde: "2px solid rgba(255,255,255,0.16)",
  radio: 52,
  gradiente: "linear-gradient(100deg, #A88CFF 0%, #E59AD9 38%, #FF94C0 64%, #FFB47E 100%)",
  brillo: "0 0 60px rgba(229,154,217,0.45)",
} as const;

export const URL_ESTUDIO = "estudiobaretta.com.ar";
