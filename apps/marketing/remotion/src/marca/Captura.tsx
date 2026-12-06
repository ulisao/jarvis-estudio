import React from "react";
import { Easing, Img, OffthreadVideo, interpolate, staticFile, useCurrentFrame } from "remotion";
import { Entra } from "./animacion";
import { ChipDemo } from "./ChipDemo";
import { useEscena } from "./contexto";
import { Contenido, FilaAuto, Firma } from "./Marco";
import { COLOR, FUENTE } from "./tokens";
import { useDimensiones } from "./useDimensiones";
import type { Captura as CapturaT } from "../guion/tipos";

/** Keeps the zoomed image covering the frame: translation limits per axis. */
function trasladar(foco: number, tamano: number, escala: number, p: number): number {
  const origen = foco * tamano;
  const deseado = tamano / 2 - origen;
  const max = origen * (escala - 1);
  const min = -(tamano - origen) * (escala - 1);
  return Math.min(max, Math.max(min, deseado * p));
}

export const Captura: React.FC<{ e: CapturaT }> = ({ e }) => {
  const { layout, duracionFrames } = useEscena();
  const frame = useCurrentFrame();
  const W = layout.anchoMedia;
  const dim = useDimensiones(e.imagen ? staticFile(e.imagen) : undefined);
  // Frame follows the image aspect (no cropping of 3:2 screenshots), within limits.
  const H = dim
    ? Math.round(
        Math.min(
          layout.altoMedia + 100,
          Math.max(layout.altoMedia - 180, W / (dim.w / dim.h)),
        ),
      )
    : layout.altoMedia;

  const zoom = e.zoom ?? { x: 0.5, y: 0.5, escala: 1.05 };
  // In stills (no duration) the zoom is already settled.
  const fin = duracionFrames ? Math.max(30, duracionFrames * 0.85) : 1;
  const progreso = duracionFrames
    ? interpolate(frame, [12, fin], [0, 1], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
        easing: Easing.bezier(0.4, 0, 0.2, 1),
      })
    : 1;
  const escala = 1 + (zoom.escala - 1) * progreso;
  const tx = trasladar(zoom.x, W, escala, progreso);
  const ty = trasladar(zoom.y, H, escala, progreso);

  const estilo: React.CSSProperties = {
    width: "100%",
    height: "100%",
    objectFit: "cover",
    display: "block",
    transformOrigin: `${zoom.x * 100}% ${zoom.y * 100}%`,
    transform: `translate(${tx}px, ${ty}px) scale(${escala})`,
  };

  return (
    <>
      <FilaAuto />
      <Contenido>
        <Entra retraso={2} distancia={30} style={{ position: "relative" }}>
          <div
            style={{
              position: "relative",
              width: W,
              height: H,
              borderRadius: 36,
              overflow: "hidden",
              border: "2px solid rgba(255,255,255,0.16)",
              boxShadow: "0 40px 100px rgba(0,0,0,0.45), 0 0 80px rgba(118,94,196,0.25)",
              background: "#0D0C14",
            }}
          >
            {e.video ? (
              <OffthreadVideo
                src={staticFile(e.video)}
                style={estilo}
                muted
                endAt={duracionFrames || undefined}
              />
            ) : (
              <Img src={staticFile(e.imagen ?? "")} style={estilo} />
            )}
          </div>
          <ChipDemo style={{ right: 36, top: -30 }} />
        </Entra>
        <Entra
          retraso={12}
          style={{
            marginTop: 64,
            fontFamily: FUENTE.sans,
            fontWeight: 500,
            fontSize: 58,
            lineHeight: 1.06,
            textWrap: "balance",
            letterSpacing: "-0.03em",
            color: COLOR.enfasis,
          }}
        >
          {e.texto}
        </Entra>
      </Contenido>
      <Firma />
    </>
  );
};
