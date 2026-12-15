import type React from "react";
import { Easing } from "remotion";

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
  bordeMarcado: "#35353f", // line-2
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

// Movimiento de la marca (DESIGN.md › motion): una sola curva firma y pocas duraciones, para que
// todas las escenas respiren igual. En frames a 30 fps.
export const MOVIMIENTO = {
  /** cubic-bezier(0.19, 1, 0.22, 1): arranca rápido y se asienta largo, sin rebote. */
  firma: Easing.bezier(0.19, 1, 0.22, 1),
  /** Entrada de un bloque (título, tarjeta). */
  entrada: 18,
  /** Entre elementos de una secuencia (palabras, filas, pasos). */
  escalon: 5,
  /** Salida de una escena. */
  salida: 6,
  /** "Escribiendo…" antes de una respuesta del negocio en un chat. */
  tipeo: 16,
} as const;

/** Verde/rojo suaves para lo que se gana o se pierde (no compiten con el espectro). */
export const ESTADO = { gana: "#86e3a9", pierde: "#ff8c9a" } as const;
