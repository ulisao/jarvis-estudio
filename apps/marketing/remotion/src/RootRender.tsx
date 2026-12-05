import React from "react";
import { Composition, type CalculateMetadataFunction } from "remotion";
import carruselEjemplo from "../ejemplos/carrusel-senales-web.json";
import historiaEjemplo from "../ejemplos/historia-repetis-tareas.json";
import reelEjemplo from "../ejemplos/reel-demo-whatsapp.json";
import { Carrusel } from "./Carrusel";
import { FPS, framesDelReel } from "./guion/duracion.mjs";
import type { Guion } from "./guion/tipos";
import { Historia } from "./Historia";
import "./marca/fuentes";
import { Reel } from "./Reel";

const reelProps = reelEjemplo as unknown as Guion;
const carruselProps = carruselEjemplo as unknown as Guion;
const historiaProps = historiaEjemplo as unknown as Guion;

const metaReel: CalculateMetadataFunction<Guion> = ({ props }) => ({
  durationInFrames: Math.max(1, framesDelReel(props)),
});
// Carrusel/Historia: frame N is screen N.
const metaPlacas: CalculateMetadataFunction<Guion> = ({ props }) => ({
  durationInFrames: Math.max(1, props.escenas.length),
});

/** Guion-driven compositions only (Reel, Carrusel, Historia). */
export const RootRender: React.FC = () => (
  <>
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
      calculateMetadata={metaPlacas}
    />
    <Composition
      id="Historia"
      component={Historia}
      width={1080}
      height={1920}
      fps={FPS}
      durationInFrames={historiaProps.escenas.length}
      defaultProps={historiaProps}
      calculateMetadata={metaPlacas}
    />
  </>
);
