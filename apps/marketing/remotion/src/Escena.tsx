import React from "react";
import { AbsoluteFill } from "remotion";
import type { Escena as EscenaT } from "./guion/tipos";
import { Captura } from "./marca/Captura";
import { Barras, Comparacion, Frase, Numero, Tarjeta } from "./marca/Motion";
import { Celular } from "./marca/Celular";
import { Chat, Lista, Navegador, Pasos } from "./marca/MotionUI";
import { Cierre } from "./marca/Cierre";
import { Presentador } from "./marca/Personaje";
import { Placa } from "./marca/Placa";
import { Portada } from "./marca/Portada";
import { Subtitulos } from "./marca/Subtitulos";

/** Renders one scene with its component (+ captions in a reel). */
export const Escena: React.FC<{ e: EscenaT; conVoz?: boolean }> = ({ e, conVoz }) => {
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
    case "numero":
      cuerpo = <Numero e={e} />;
      break;
    case "frase":
      cuerpo = <Frase e={e} />;
      break;
    case "tarjeta":
      cuerpo = <Tarjeta e={e} />;
      break;
    case "barras":
      cuerpo = <Barras e={e} />;
      break;
    case "comparacion":
      cuerpo = <Comparacion e={e} />;
      break;
    case "chat":
      cuerpo = <Chat e={e} />;
      break;
    case "pasos":
      cuerpo = <Pasos e={e} />;
      break;
    case "navegador":
      cuerpo = <Navegador e={e} />;
      break;
    case "lista":
      cuerpo = <Lista e={e} />;
      break;
    case "presentador":
      cuerpo = <Presentador e={e} />;
      break;
  }
  return (
    <AbsoluteFill>
      {cuerpo}
      {conVoz ? null : <Subtitulos texto={e.subtitulo} />}
    </AbsoluteFill>
  );
};
