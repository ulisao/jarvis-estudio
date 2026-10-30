import React from "react";
import { AbsoluteFill, Sequence, useCurrentFrame, useVideoConfig } from "remotion";
import { Escena } from "./Escena";
import type { Guion } from "./guion/tipos";
import { ProveedorEscena } from "./marca/contexto";
import { Fondo } from "./marca/Fondo";
import { layoutPara } from "./marca/layout";

/** Frames of animation already elapsed when a slide is rendered as a still. */
const ASENTADO = 120;

/**
 * Carousel: frame N of this composition IS slide N (0-based). Render each one
 * with `remotion still Carrusel out/NN.png --frame=N`. The scene is shifted
 * ASENTADO frames so every entrance animation has finished.
 */
export const Carrusel: React.FC<Guion> = (guion) => {
  const { width, height } = useVideoConfig();
  const frame = useCurrentFrame();
  const layout = layoutPara(width, height);
  const i = Math.min(Math.max(frame, 0), guion.escenas.length - 1);
  const e = guion.escenas[i];
  const etiquetaGlobal =
    guion.escenas.find((x) => x.componente === "portada")?.etiqueta ?? "Baretta";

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
