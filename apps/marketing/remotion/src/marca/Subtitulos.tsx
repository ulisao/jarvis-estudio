import React from "react";
import { useEntrada } from "./animacion";
import { useEscena } from "./contexto";
import { COLOR, FUENTE } from "./tokens";

/** Reel-only burned caption, above the signature safe zone, max 2 lines. */
export const Subtitulos: React.FC<{ texto?: string }> = ({ texto }) => {
  const { layout, esReel } = useEscena();
  const p = useEntrada(8, 10);
  if (!esReel || !texto) return null;
  return (
    <div
      style={{
        position: "absolute",
        left: layout.margen,
        right: layout.margen,
        bottom: layout.alto - layout.subtitulosBottom,
        display: "flex",
        justifyContent: "center",
        opacity: p,
        transform: `translateY(${(1 - p) * 14}px)`,
      }}
    >
      <div
        style={{
          maxWidth: "100%",
          padding: "20px 34px",
          borderRadius: 30,
          background: "rgba(27,26,38,0.78)",
          border: "2px solid rgba(255,255,255,0.10)",
          fontFamily: FUENTE.sans,
          fontWeight: 500,
          fontSize: 44,
          lineHeight: 1.22,
          letterSpacing: "-0.015em",
          textAlign: "center",
          textWrap: "balance",
          color: COLOR.enfasis,
          display: "-webkit-box",
          WebkitLineClamp: 2,
          WebkitBoxOrient: "vertical",
          overflow: "hidden",
        }}
      >
        {texto}
      </div>
    </div>
  );
};
