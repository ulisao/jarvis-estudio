import React from "react";
import { Entra } from "./animacion";
import { useEscena } from "./contexto";
import { OrbeAnillo } from "./Orbe";
import { COLOR, FUENTE } from "./tokens";

/** Signature: ring orb + "Baretta", optional left-hand text (with arrow). */
export const Firma: React.FC<{ izquierda?: string; flecha?: boolean; enReel?: boolean }> = ({
  izquierda: izquierdaProp,
  flecha,
  enReel,
}) => {
  let izquierda = izquierdaProp;
  const { layout, esReel, indice, total } = useEscena();
  // In a reel one persistent signature is drawn by Reel itself (no per-scene flicker).
  if (esReel && !enReel) return null;
  // Left text of stills (as in the approved renders): carousel "deslizá →" (the last
  // slide says where we are), story "Marcos Juárez".
  if (izquierda === undefined && !esReel) {
    if (layout.esHistoria) izquierda = "Marcos Juárez";
    else if (indice === total - 1) izquierda = "Marcos Juárez, Córdoba";
    else {
      izquierda = "deslizá →";
    }
  }
  return (
    <Entra
      retraso={6}
      distancia={12}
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
          {flecha ? " →" : null}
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
export const Contenido: React.FC<{
  children: React.ReactNode;
  alinear?: "center" | "flex-start";
  /** Fixed top (stills only); defaults to the editorial top of the format. */
  top?: number;
}> = ({ children, alinear, top }) => {
  const { layout, esReel } = useEscena();
  // Stills are editorial (top-aligned, like the approved renders); the reel stays centered.
  const arriba = esReel ? layout.contenidoTop : (top ?? layout.topEditorial);
  alinear = alinear ?? (esReel ? "center" : "flex-start");
  return (
    <div
      style={{
        position: "absolute",
        left: layout.margen,
        right: layout.margen,
        top: arriba,
        height: layout.contenidoBottom - arriba,
        display: "flex",
        flexDirection: "column",
        justifyContent: alinear,
      }}
    >
      {children}
    </div>
  );
};

/** "02 / 06" in the carousel; "2 / 3" in a story (as in the approved renders). */
export function contadorAuto(indice: number, total: number, historia = false): string {
  const p = (n: number) => (historia ? String(n) : String(n).padStart(2, "0"));
  return `${p(indice + 1)} / ${p(total)}`;
}

/** Row used by carousel slides that have no label of their own. */
export const FilaAuto: React.FC = () => {
  const { esReel, indice, total, etiquetaGlobal, layout } = useEscena();
  if (esReel) return null;
  return (
    <FilaEtiquetas
      etiqueta={etiquetaGlobal}
      contador={contadorAuto(indice, total, layout.esHistoria)}
    />
  );
};
