import React from "react";
import { Composition, type CalculateMetadataFunction } from "remotion";
import carruselEjemplo from "../ejemplos/carrusel-senales-web.json";
import reelEjemplo from "../ejemplos/reel-demo-whatsapp.json";
import { Carrusel } from "./Carrusel";
import { FPS, framesDelReel } from "./guion/duracion.mjs";
import type { Guion } from "./guion/tipos";
import "./marca/fuentes";
import { FRAMES_REEL_ULISAO, ReelUlisao3AM } from "./piezas/ulisao3am/ReelUlisao3AM";
import { Reel } from "./Reel";

const reelProps = reelEjemplo as unknown as Guion;
const carruselProps = carruselEjemplo as unknown as Guion;

const metaReel: CalculateMetadataFunction<Guion> = ({ props }) => ({
  durationInFrames: Math.max(1, framesDelReel(props)),
});

const metaCarrusel: CalculateMetadataFunction<Guion> = ({ props }) => ({
  durationInFrames: Math.max(1, props.escenas.length),
});

export const Root: React.FC = () => (
  <>
    <Composition
      id="ReelUlisao3AM"
      component={ReelUlisao3AM}
      width={1080}
      height={1920}
      fps={FPS}
      durationInFrames={FRAMES_REEL_ULISAO}
    />
    <Composition
      id="Reel"
      component={Reel}
      width={1080}
      height={1920}
      fps={FPS}
      durationInFrames={framesDelReel(reelProps)}
      defaultProps={reelProps}
      calculateMetadata={metaReel}
    />
    <Composition
      id="Carrusel"
      component={Carrusel}
      width={1080}
      height={1350}
      fps={FPS}
      durationInFrames={carruselProps.escenas.length}
      defaultProps={carruselProps}
      calculateMetadata={metaCarrusel}
    />
  </>
);
