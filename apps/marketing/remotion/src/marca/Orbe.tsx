import React from "react";
import { ORBE } from "./tokens";

/** Solid orb dot, sized in em so it sits after a word like a period. */
export const OrbePunto: React.FC<{ tamano?: string; margen?: string }> = ({
  tamano = "0.2em",
  margen = "0.06em",
}) => (
  <span
    style={{
      display: "inline-block",
      width: tamano,
      height: tamano,
      marginLeft: margen,
      borderRadius: "50%",
      background: ORBE.conico,
      filter: ORBE.sombra,
    }}
  />
);

/** Ring orb (conic gradient masked into a ring). The glow lives on a wrapper
 * because CSS applies `mask` after `filter`, which would clip the shadow. */
export const OrbeAnillo: React.FC<{ tamano: number; style?: React.CSSProperties }> = ({
  tamano,
  style,
}) => (
  <div
    style={{
      width: tamano,
      height: tamano,
      filter: ORBE.sombra,
      flexShrink: 0,
      ...style,
    }}
  >
    <div
      style={{
        width: "100%",
        height: "100%",
        borderRadius: "50%",
        background: ORBE.conico,
        WebkitMaskImage: ORBE.mascaraAnillo,
        maskImage: ORBE.mascaraAnillo,
      }}
    />
  </div>
);
