import type React from "react";

// Paleta de DESIGN.md (2026-12): ink casi negro, texto hueso, el espectro solo en logo y auroras.
export const COLOR = {
  fondo: "#09090c", // ink
  fondoAlt1: "#0e0e13", // ink-2
  fondoAlt2: "#16161d", // ink-3
  titulo: "#eeebe5", // bone
  enfasis: "#eeebe5",
  etiqueta: "#696772", // smoke (kickers mono)
  numero: "#696772",
  linea: "#23232b", // line
  oscuro: "#09090c",
  cuerpo: "#a4a1ab", // ash
  tenue: "#696772",
  marca: "rgba(238,235,229,0.35)",
} as const;

export const FUENTE = {
  sans: '"Instrument Sans", system-ui, sans-serif',
  serif: '"Instrument Serif", Georgia, serif',
  mono: '"IBM Plex Mono", ui-monospace, monospace',
} as const;

export const MARGEN = 70;

/** Gradient used for accent text (list numbers, call to action). */
export const ACENTO = "linear-gradient(90deg, #9d82ff, #ff8cc6 55%, #ffbd7f)";

/** Gradient text: the clip makes the fill transparent. */
export const textoAcento: React.CSSProperties = {
  background: ACENTO,
  WebkitBackgroundClip: "text",
  backgroundClip: "text",
  color: "transparent",
  WebkitTextFillColor: "transparent",
};

// Aurora de fondo (DESIGN.md): violeta dominante, rosa/ámbar en una esquina, a baja opacidad.
export const GLOW = {
  violeta: "radial-gradient(circle, rgba(157,130,255,0.30) 0%, rgba(157,130,255,0) 65%)",
  ambar: "radial-gradient(circle, rgba(255,189,127,0.16) 0%, rgba(255,189,127,0) 65%)",
  teal: "radial-gradient(circle, rgba(127,230,255,0.10) 0%, rgba(127,230,255,0) 65%)",
  vino: "radial-gradient(circle, rgba(255,140,198,0.16) 0%, rgba(255,140,198,0) 65%)",
} as const;

export const ORBE = {
  conico:
    "conic-gradient(from 210deg, #7fe6ff, #9d82ff, #ff8cc6, #ffbd7f, #7fe6ff)",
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
