import React from "react";
import { AbsoluteFill, Audio, Easing, Sequence, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Escena } from "./Escena";
import { framesDelReel, limitesEscenas } from "./guion/duracion.mjs";
import type { Guion, Transicion } from "./guion/tipos";
import { ProveedorEscena, type ContextoEscena } from "./marca/contexto";
import { Fondo } from "./marca/Fondo";
import { layoutPara } from "./marca/layout";
import { Firma } from "./marca/Marco";
import { SubtitulosVoz } from "./marca/SubtitulosVoz";
import { Personaje } from "./marca/Personaje";
import { MOVIMIENTO } from "./marca/tokens";

/**
 * Frames of the scene change. The outgoing scene fades out over its last
 * SOLAPE frames; the incoming one only starts entering after that window, so
 * two big titles are never on screen together.
 */
export const SOLAPE = MOVIMIENTO.salida;

/**
 * How a scene leaves (guion `transicion`, reel only). The incoming scene always builds itself
 * with its own entrance, so the exit is what gives the cut its character:
 * - fundido: plain fade (default)
 * - deslizar: lifts up and fades, like a page being pushed
 * - zoom: pushes towards the camera with a blur
 * - barrido: a wipe from the bottom with a thin spectrum edge
 */
export function estiloSalida(transicion: Transicion | undefined, p: number): React.CSSProperties {
  // p: 0 = scene fully on screen, 1 = gone.
  switch (transicion) {
    case "deslizar":
      return { opacity: 1 - p, transform: `translateY(${-160 * p}px)` };
    case "zoom":
      return { opacity: 1 - p, transform: `scale(${1 + 0.12 * p})`, filter: `blur(${10 * p}px)` };
    case "barrido":
      return { clipPath: `inset(0 0 ${100 * p}% 0)` };
    default:
      return { opacity: 1 - p };
  }
}

const Saliente: React.FC<{
  duracion: number;
  ultima: boolean;
  transicion?: Transicion;
  children: React.ReactNode;
}> = ({ duracion, ultima, transicion, children }) => {
  const frame = useCurrentFrame();
  const p = ultima
    ? 0
    : interpolate(frame, [duracion - SOLAPE, duracion], [0, 1], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
        easing: Easing.in(Easing.cubic),
      });
  const { height } = useVideoConfig();
  return (
    <>
      <AbsoluteFill style={estiloSalida(transicion, p)}>{children}</AbsoluteFill>
      {transicion === "barrido" && p > 0 && p < 1 ? (
        <div
          style={{
            position: "absolute",
            left: 0,
            right: 0,
            top: height * (1 - p) - 3,
            height: 6,
            background: "linear-gradient(90deg, #7fe6ff, #9d82ff, #ff8cc6, #ffbd7f)",
            boxShadow: "0 0 30px rgba(157,130,255,0.8)",
          }}
        />
      ) : null}
    </>
  );
};

/** The signature persists across scenes and leaves just before the closing. */
const FirmaReel: React.FC<{ hasta: number; sale: boolean }> = ({ hasta, sale }) => {
  const frame = useCurrentFrame();
  const opacidad = sale
    ? interpolate(frame, [hasta - SOLAPE, hasta], [1, 0], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      })
    : 1;
  return (
    <AbsoluteFill style={{ opacity: opacidad }}>
      <Firma enReel />
    </AbsoluteFill>
  );
};

export const Reel: React.FC<Guion> = (guion) => {
  const { width, height } = useVideoConfig();
  const layout = layoutPara(width, height);
  const limites = limitesEscenas(guion);
  const etiquetaGlobal =
    guion.escenas.find((e) => e.componente === "portada")?.etiqueta ?? "Baretta";
  const total = framesDelReel(guion);
  const idxCierre = guion.escenas.findIndex((e) => e.componente === "cierre");
  const finFirma = idxCierre >= 0 ? limites[idxCierre].desde : total;

  const base = (i: number, duracionFrames: number): ContextoEscena => ({
    layout,
    esReel: true,
    esDemo: guion.es_demo,
    indice: i,
    total: guion.escenas.length,
    duracionFrames,
    etiquetaGlobal,
  });

  return (
    <AbsoluteFill>
      <Fondo deriva />
      {guion.escenas.map((e, i) => {
        const ultima = i === guion.escenas.length - 1;
        const { desde, duracion } = limites[i];
        const entrada = i === 0 ? 0 : SOLAPE;
        return (
          <Sequence key={i} from={desde} durationInFrames={duracion} name={`${i + 1} ${e.componente}`}>
            <ProveedorEscena valor={base(i, duracion - entrada - (ultima ? 0 : SOLAPE))}>
              <Saliente duracion={duracion} ultima={ultima} transicion={e.transicion}>
                <Sequence from={entrada} layout="none">
                  <Escena e={e} conVoz={Boolean(guion.audio)} />
                </Sequence>
              </Saliente>
            </ProveedorEscena>
          </Sequence>
        );
      })}
      {guion.escenas.some((e) => e.componente === "presentador") ? (
        <ProveedorEscena valor={base(0, total)}>
          <Personaje
            audio={guion.audio}
            rangos={guion.escenas
              .map((e, i) =>
                e.componente === "presentador"
                  ? { desde: limites[i].desde, hasta: limites[i].desde + limites[i].duracion, pose: e.pose }
                  : null,
              )
              .filter((r): r is NonNullable<typeof r> => r !== null)}
          />
        </ProveedorEscena>
      ) : null}
      {guion.audio ? (
        <>
          <Audio src={staticFile(guion.audio.archivo)} />
          <ProveedorEscena valor={base(0, total)}>
            <SubtitulosVoz
              audio={guion.audio}
              ocultar={(guion.audio.sin_subtitulos ?? [])
                .filter((i) => limites[i])
                .map((i) => [limites[i].desde, limites[i].desde + limites[i].duracion] as [number, number])}
            />
          </ProveedorEscena>
        </>
      ) : null}
      {finFirma > 0 ? (
        <Sequence from={0} durationInFrames={finFirma} name="firma">
          <ProveedorEscena valor={base(0, finFirma)}>
            <FirmaReel hasta={finFirma} sale={idxCierre >= 0} />
          </ProveedorEscena>
        </Sequence>
      ) : null}
    </AbsoluteFill>
  );
};
