import React from "react";
import { AbsoluteFill, Sequence, useCurrentFrame, useVideoConfig } from "remotion";
import { Escena } from "./Escena";
import type { Guion } from "./guion/tipos";
import { ProveedorEscena } from "./marca/contexto";
import { Fondo } from "./marca/Fondo";
import { layoutPara } from "./marca/layout";

/** Frames of animation already elapsed when a screen is rendered as a still. */
const ASENTADO = 120;

/**
 * Story: frame N of this composition IS screen N (0-based), 1080x1920.
 * Render each one with `remotion still Historia out/NN.png --frame=N`.
 * A screen with a `sticker` keeps y≈1100–1450 free for the sticker placed by hand.
 */
export const Historia: React.FC<Guion> = (guion) => {
  const { width, height } = useVideoConfig();
  const frame = useCurrentFrame();
  const base = layoutPara(width, height);
  const i = Math.min(Math.max(frame, 0), guion.escenas.length - 1);
  const e = guion.escenas[i];
  const etiquetaGlobal =
    guion.escenas.find((x) => x.componente === "portada")?.etiqueta ?? "Estudio Baretta";
  const layout = { ...base, contenidoBottom: "sticker" in e && e.sticker ? 1060 : base.contenidoBottom };

  return (
    <AbsoluteFill>
      <Fondo />
      <Sequence from={-ASENTADO} layout="none">
        <ProveedorEscena
          valor={{
            layout,
            esReel: false,
            esDemo: guion.es_demo,
            indice: i,
            total: guion.escenas.length,
            etiquetaGlobal,
          }}
        >
          <Escena e={e} />
        </ProveedorEscena>
      </Sequence>
    </AbsoluteFill>
  );
};
