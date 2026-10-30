import React from "react";
import { AbsoluteFill, Sequence, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { Escena } from "./Escena";
import { limitesEscenas } from "./guion/duracion.mjs";
import type { Guion } from "./guion/tipos";
import { ProveedorEscena } from "./marca/contexto";
import { Fondo } from "./marca/Fondo";
import { layoutPara } from "./marca/layout";

/**
 * Frames a scene lingers into the next one while fading out. The incoming
 * scene needs no fade of its own: every element enters with its own spring,
 * so the two never compete as full-strength titles.
 */
export const SOLAPE = 6;

const Fundido: React.FC<{
  duracion: number;
  ultima: boolean;
  children: React.ReactNode;
}> = ({ duracion, ultima, children }) => {
  const frame = useCurrentFrame();
  const sale = ultima
    ? 1
    : interpolate(frame, [duracion, duracion + SOLAPE], [1, 0], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });
  return <AbsoluteFill style={{ opacity: sale }}>{children}</AbsoluteFill>;
};

export const Reel: React.FC<Guion> = (guion) => {
  const { width, height } = useVideoConfig();
  const layout = layoutPara(width, height);
  const limites = limitesEscenas(guion);
  const etiquetaGlobal =
    guion.escenas.find((e) => e.componente === "portada")?.etiqueta ?? "Baretta";

  return (
    <AbsoluteFill>
      <Fondo deriva />
      {guion.escenas.map((e, i) => {
        const ultima = i === guion.escenas.length - 1;
        const { desde, duracion } = limites[i];
        return (
          <Sequence
            key={i}
            from={desde}
            durationInFrames={duracion + (ultima ? 0 : SOLAPE)}
            name={`${i + 1} ${e.componente}`}
          >
            <ProveedorEscena
              valor={{
                layout,
                esReel: true,
                esDemo: guion.es_demo,
                indice: i,
                total: guion.escenas.length,
                duracionFrames: duracion,
                etiquetaGlobal,
              }}
            >
              <Fundido duracion={duracion} ultima={ultima}>
                <Escena e={e} />
              </Fundido>
            </ProveedorEscena>
          </Sequence>
        );
      })}
    </AbsoluteFill>
  );
};
