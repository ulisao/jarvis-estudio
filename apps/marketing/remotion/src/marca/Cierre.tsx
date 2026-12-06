import { LineaConEnfasis, segmentarEnfasis } from "./enfasis";
import React from "react";
import { Entra } from "./animacion";
import { useEscena } from "./contexto";
import { Contenido, FilaAuto } from "./Marco";
import { OrbeAnillo, OrbePunto } from "./Orbe";
import { ajustarTitulo, puntoOrbe } from "./texto";
import { COLOR, FUENTE, URL_ESTUDIO } from "./tokens";
import type { Cierre as CierreT } from "../guion/tipos";

/** Closing: the mark drawn in code (ring orb + "Baretta"), the call to action and the web address. */
export const Cierre: React.FC<{ e: CierreT }> = ({ e }) => {
  const { layout } = useEscena();
  const cta = e.cta ?? URL_ESTUDIO;
  // The orb dot replaces a final period; after "?" or "!" there is no dot.
  const { texto, orbe } = puntoOrbe(cta);
  const t = ajustarTitulo(texto, {
    anchoPx: layout.ancho - 2 * layout.margen - 40,
    tracking: -0.04,
    maxLineas: 3,
    maxSize: layout.esHistoria ? 104 : 92,
    minSize: 60,
  });
  const anillo = layout.esHistoria ? 200 : 170;
  const marca = layout.esHistoria ? 176 : 150;

  return (
    <>
      <FilaAuto />
      <Contenido>
        <Entra
          retraso={2}
          distancia={30}
          style={{ display: "flex", alignItems: "center", gap: marca * 0.2 }}
        >
          <OrbeAnillo tamano={anillo} />
          <span
            style={{
              fontFamily: FUENTE.sans,
              fontWeight: 500,
              fontSize: marca,
              letterSpacing: "-0.03em",
              lineHeight: 1,
              color: COLOR.enfasis,
              textShadow: "0 0 40px rgba(190,170,255,0.4)",
            }}
          >
            Baretta
          </span>
        </Entra>
        <div
          style={{
            marginTop: layout.esHistoria ? 110 : 80,
            fontFamily: FUENTE.sans,
            fontWeight: 500,
            fontSize: t.size,
            lineHeight: 0.95,
            letterSpacing: "-0.045em",
            color: COLOR.enfasis,
          }}
        >
          {segmentarEnfasis(t.lineas).map((segs, i) => (
            <Entra key={i} retraso={9 + i * 4} distancia={24}>
              <LineaConEnfasis segmentos={segs} />
              {i === t.lineas.length - 1 && orbe ? <OrbePunto /> : null}
            </Entra>
          ))}
        </div>
        {e.cta ? (
          <Entra
            retraso={9 + t.lineas.length * 4 + 3}
            style={{
              marginTop: 40,
              fontFamily: FUENTE.mono,
              fontSize: 28,
              letterSpacing: "0.04em",
              color: COLOR.etiqueta,
            }}
          >
            {URL_ESTUDIO}
          </Entra>
        ) : null}
      </Contenido>
    </>
  );
};
