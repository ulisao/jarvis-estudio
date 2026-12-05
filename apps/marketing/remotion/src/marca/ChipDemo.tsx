import React from "react";
import { Entra } from "./animacion";
import { useEscena } from "./contexto";
import { OrbePunto } from "./Orbe";
import { COLOR, FUENTE, PILDORA } from "./tokens";

/** Small "demo" chip. Renders only when the guion has es_demo: true. */
export const ChipDemo: React.FC<{ style?: React.CSSProperties }> = ({ style }) => {
  const { esDemo } = useEscena();
  if (!esDemo) return null;
  return (
    <Entra retraso={10} distancia={8} style={{ position: "absolute", ...style }}>
      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: 12,
          padding: "12px 26px",
          borderRadius: PILDORA.radio,
          background: "rgba(36,33,58,0.86)",
          border: PILDORA.borde,
          fontFamily: FUENTE.mono,
          fontWeight: 500,
          fontSize: 24,
          letterSpacing: "0.12em",
          textTransform: "uppercase",
          color: COLOR.titulo,
          lineHeight: 1,
        }}
      >
        <span style={{ fontSize: 24, display: "flex", alignItems: "center" }}>
          <OrbePunto tamano="0.42em" margen="0" />
        </span>
        demo
      </div>
    </Entra>
  );
};

/** "Ejemplo ilustrativo" tag of the stills (carousel slides with an illustrative UI). */
export const EtiquetaIlustrativa: React.FC = () => {
  const { layout } = useEscena();
  return (
    <Entra
      distancia={8}
      style={{
        position: "absolute",
        left: layout.margen,
        top: 215,
        padding: "10px 20px",
        border: `2px solid ${COLOR.marca}`,
        borderRadius: 999,
        fontFamily: FUENTE.mono,
        fontSize: 24,
        letterSpacing: "0.06em",
        textTransform: "uppercase",
        color: COLOR.titulo,
        lineHeight: 1.2,
      }}
    >
      Ejemplo ilustrativo
    </Entra>
  );
};
