import React from "react";
import { AbsoluteFill } from "remotion";
import type { Escena as EscenaT } from "./guion/tipos";
import { Captura } from "./marca/Captura";
import { Celular } from "./marca/Celular";
import { Cierre } from "./marca/Cierre";
import { Placa } from "./marca/Placa";
import { Portada } from "./marca/Portada";
import { Subtitulos } from "./marca/Subtitulos";

/** Renders one scene with its component (+ captions in a reel). */
export const Escena: React.FC<{ e: EscenaT }> = ({ e }) => {
  let cuerpo: React.ReactNode;
  switch (e.componente) {
    case "portada":
      cuerpo = <Portada e={e} />;
      break;
    case "placa":
      cuerpo = <Placa e={e} />;
      break;
    case "celular":
      cuerpo = <Celular e={e} />;
      break;
    case "captura":
      cuerpo = <Captura e={e} />;
      break;
    case "cierre":
      cuerpo = <Cierre e={e} />;
      break;
  }
  return (
    <AbsoluteFill>
      {cuerpo}
      <Subtitulos texto={e.subtitulo} />
    </AbsoluteFill>
  );
};
