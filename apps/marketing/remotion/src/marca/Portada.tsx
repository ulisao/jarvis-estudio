import React from "react";
import { Entra } from "./animacion";
import { useEscena } from "./contexto";
import { BrillosExtra } from "./Fondo";
import { Contenido, FilaEtiquetas, Firma, contadorAuto } from "./Marco";
import { OrbePunto } from "./Orbe";
import { ajustarTitulo, puntoOrbe } from "./texto";
import { COLOR, FUENTE } from "./tokens";
import type { Portada as PortadaT } from "../guion/tipos";

export const Portada: React.FC<{ e: PortadaT }> = ({ e }) => {
  const { layout, esReel, indice, total } = useEscena();
  const ancho = layout.ancho - 2 * layout.margen;
  const { texto: tituloTexto, orbe } = puntoOrbe(e.titulo);
  const t = ajustarTitulo(tituloTexto, {
    anchoPx: ancho - 60,
    tracking: -0.05,
    maxLineas: 3,
    maxSize: 196,
    maxUnaLinea: 300,
    minSize: 110,
  });
  const contador = e.contador ?? (esReel ? undefined : contadorAuto(indice, total));
  const ultima = t.lineas.length - 1;

  return (
    <>
      <BrillosExtra />
      <FilaEtiquetas etiqueta={e.etiqueta} contador={contador} />
      <Contenido>
        <div
          style={{
            fontFamily: FUENTE.sans,
            fontWeight: 600,
            fontSize: t.size,
            lineHeight: t.lineas.length === 1 ? 0.82 : 0.86,
            letterSpacing: "-0.05em",
            color: COLOR.titulo,
          }}
        >
          {t.lineas.map((linea, i) => (
            <Entra key={i} retraso={3 + i * 4} distancia={30}>
              {linea}
              {i === ultima && orbe ? <OrbePunto /> : null}
            </Entra>
          ))}
        </div>
        {e.texto ? (
          <Entra
            retraso={3 + t.lineas.length * 4 + 3}
            style={{
              marginTop: 56,
              maxWidth: 820,
              fontFamily: FUENTE.mono,
              fontSize: 31,
              lineHeight: 1.55,
              color: COLOR.titulo,
            }}
          >
            {e.texto}
          </Entra>
        ) : null}
      </Contenido>
      <Firma izquierda={esReel ? undefined : "deslizá"} flecha={!esReel} />
    </>
  );
};
