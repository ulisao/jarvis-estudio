import React from "react";
import { Entra } from "./animacion";
import { useEscena } from "./contexto";
import { OrbeAnillo } from "./Orbe";
import { COLOR, FUENTE } from "./tokens";

const Flecha: React.FC = () => (
  <svg width="44" height="22" viewBox="0 0 44 22" fill="none" style={{ marginLeft: 14 }}>
    <path
      d="M2 11h38M30 3l9 8-9 8"
      stroke="currentColor"
      strokeWidth="2.5"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
);

/** Signature: ring orb + "Baretta", optional left-hand text (with arrow). */
export const Firma: React.FC<{ izquierda?: string; flecha?: boolean }> = ({
  izquierda,
  flecha,
}) => {
  const { layout, esReel, indice } = useEscena();
  // In a reel the signature stays put after the first scene (no re-entry flicker).
  const quieta = esReel && indice > 0;
  return (
    <Entra
      retraso={quieta ? -30 : 6}
      distancia={quieta ? 0 : 12}
      style={{
        position: "absolute",
        left: layout.margen,
        right: layout.margen,
        top: layout.firmaY,
        display: "flex",
        alignItems: "center",
        justifyContent: izquierda ? "space-between" : "flex-end",
      }}
    >
      {izquierda ? (
        <div
          style={{
            display: "flex",
            alignItems: "center",
            fontFamily: FUENTE.mono,
            fontSize: 28,
            color: "rgba(221,216,208,0.85)",
          }}
        >
          {izquierda}
          {flecha ? <Flecha /> : null}
        </div>
      ) : null}
      <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
        <OrbeAnillo tamano={46} />
        <span
          style={{
            fontFamily: FUENTE.sans,
            fontWeight: 600,
            fontSize: 44,
            letterSpacing: "-0.02em",
            color: COLOR.enfasis,
            textShadow: "0 0 24px rgba(190,170,255,0.4)",
            lineHeight: 1,
          }}
        >
          Baretta
        </span>
      </div>
    </Entra>
  );
};

/** Top row: `[ Etiqueta ]` left, `01 / 03` right. */
export const FilaEtiquetas: React.FC<{ etiqueta?: string; contador?: string }> = ({
  etiqueta,
  contador,
}) => {
  const { layout } = useEscena();
  if (!etiqueta && !contador) return null;
  return (
    <Entra
      distancia={10}
      style={{
        position: "absolute",
        left: layout.margen,
        right: layout.margen,
        top: layout.etiquetasY,
        display: "flex",
        justifyContent: "space-between",
        fontFamily: FUENTE.mono,
        fontWeight: 400,
        fontSize: 26,
        letterSpacing: "0.06em",
        textTransform: "uppercase",
        color: COLOR.etiqueta,
        lineHeight: 1,
      }}
    >
      <span>{etiqueta ? `[ ${etiqueta} ]` : ""}</span>
      <span>{contador ?? ""}</span>
    </Entra>
  );
};

/** Content band shared by every scene: centered between the safe zones. */
export const Contenido: React.FC<{ children: React.ReactNode; alinear?: "center" | "flex-start" }> = ({
  children,
  alinear = "center",
}) => {
  const { layout } = useEscena();
  return (
    <div
      style={{
        position: "absolute",
        left: layout.margen,
        right: layout.margen,
        top: layout.contenidoTop,
        height: layout.contenidoBottom - layout.contenidoTop,
        display: "flex",
        flexDirection: "column",
        justifyContent: alinear,
      }}
    >
      {children}
    </div>
  );
};

export function contadorAuto(indice: number, total: number): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${p(indice + 1)} / ${p(total)}`;
}

/** Row used by carousel slides that have no label of their own. */
export const FilaAuto: React.FC = () => {
  const { esReel, indice, total, etiquetaGlobal } = useEscena();
  if (esReel) return null;
  return <FilaEtiquetas etiqueta={etiquetaGlobal} contador={contadorAuto(indice, total)} />;
};
