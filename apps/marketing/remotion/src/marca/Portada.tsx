import React from "react";
import { Entra } from "./animacion";
import { useEscena } from "./contexto";
import { Contenido, FilaEtiquetas, Firma, contadorAuto } from "./Marco";
import { OrbePunto } from "./Orbe";
import { ajustarTituloEnCaja, puntoOrbe } from "./texto";
import { COLOR, FUENTE } from "./tokens";
import { LineaConEnfasis, segmentarEnfasis } from "./enfasis";
import type { Portada as PortadaT } from "../guion/tipos";

export const Portada: React.FC<{ e: PortadaT }> = ({ e }) => {
  const { layout, esReel, indice, total } = useEscena();
  const carrusel = !esReel && !layout.esHistoria;
  const ancho = layout.ancho - 2 * layout.margen;
  const { texto: tituloTexto, orbe } = puntoOrbe(e.titulo);
  // Carousel cover: title box y=250..1010, max 150 px. Story: y=430.., up to 156 px.
  const t = ajustarTituloEnCaja(tituloTexto, {
    anchoPx: ancho - (carrusel ? 0 : 60),
    alto: esReel ? 560 : carrusel ? 760 : e.sticker ? 620 : 760,
    tracking: -0.05,
    lineHeight: esReel ? 0.9 : 0.98,
    maxSize: esReel ? 196 : carrusel ? 150 : 156,
    minSize: esReel ? 110 : 72,
  });
  const contador =
    e.contador ?? (esReel ? undefined : contadorAuto(indice, total, layout.esHistoria));
  const ultima = t.lineas.length - 1;

  return (
    <>
      <FilaEtiquetas etiqueta={e.etiqueta} contador={contador} />
      <Contenido top={carrusel ? 250 : undefined}>
        <div
          style={{
            fontFamily: FUENTE.sans,
            fontWeight: 500,
            fontSize: t.size,
            lineHeight: esReel ? (t.lineas.length === 1 ? 0.82 : 0.86) : 0.98,
            letterSpacing: "-0.05em",
            color: COLOR.enfasis,
          }}
        >
          {segmentarEnfasis(t.lineas).map((segs, i) => (
            <Entra key={i} retraso={3 + i * 4} distancia={30}>
              <LineaConEnfasis segmentos={segs} />
              {i === ultima && orbe ? <OrbePunto /> : null}
            </Entra>
          ))}
        </div>
        {e.texto && !carrusel ? (
          <Entra
            retraso={3 + t.lineas.length * 4 + 3}
            style={{
              marginTop: 56,
              maxWidth: 820,
              fontFamily: FUENTE.sans,
              fontSize: esReel ? 34 : 30,
              lineHeight: esReel ? 1.55 : 1.5,
              color: COLOR.cuerpo,
            }}
          >
            {e.texto}
          </Entra>
        ) : null}
      </Contenido>
      {e.texto && carrusel ? (
        <Entra
          retraso={3 + t.lineas.length * 4 + 3}
          style={{
            position: "absolute",
            left: layout.margen,
            right: layout.margen,
            top: 1050,
            paddingTop: 28,
            borderTop: `2px solid ${COLOR.linea}`,
            fontFamily: FUENTE.sans,
            fontSize: 30,
            lineHeight: 1.5,
            color: COLOR.cuerpo,
          }}
        >
          {e.texto}
        </Entra>
      ) : null}
      <Firma />
    </>
  );
};
