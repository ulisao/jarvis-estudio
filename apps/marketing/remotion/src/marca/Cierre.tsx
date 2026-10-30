import React from "react";
import { Img, staticFile } from "remotion";
import { Entra } from "./animacion";
import { useEscena } from "./contexto";
import { BrillosExtra } from "./Fondo";
import { Contenido, FilaAuto } from "./Marco";
import { OrbePunto } from "./Orbe";
import { ajustarTitulo } from "./texto";
import { COLOR, FUENTE, URL_ESTUDIO } from "./tokens";
import type { Cierre as CierreT } from "../guion/tipos";

/** Closing: logo lockup, call to action (or the web address) and the orb. */
export const Cierre: React.FC<{ e: CierreT }> = ({ e }) => {
  const { layout } = useEscena();
  const cta = e.cta ?? URL_ESTUDIO;
  // The orb dot replaces a final period.
  const t = ajustarTitulo(cta.replace(/\.$/, ""), {
    anchoPx: layout.ancho - 2 * layout.margen - 40,
    tracking: -0.04,
    maxLineas: 3,
    maxSize: layout.esHistoria ? 104 : 92,
    minSize: 60,
  });
  const altoLogo = Math.round((layout.anchoLogo * 1107) / 2000);

  return (
    <>
      <BrillosExtra />
      <FilaAuto />
      <Contenido>
        <Entra retraso={2} distancia={30}>
          <div
            style={{
              width: layout.anchoLogo,
              height: altoLogo,
              borderRadius: 40,
              overflow: "hidden",
              border: "2px solid rgba(255,255,255,0.16)",
              boxShadow: "0 0 90px rgba(170,140,255,0.28)",
            }}
          >
            <Img
              src={staticFile("assets/marca/logo-baretta-horizontal.png")}
              style={{ width: "100%", height: "100%", objectFit: "cover", display: "block" }}
            />
          </div>
        </Entra>
        <div
          style={{
            marginTop: layout.esHistoria ? 72 : 52,
            fontFamily: FUENTE.sans,
            fontWeight: 600,
            fontSize: t.size,
            lineHeight: 0.95,
            letterSpacing: "-0.04em",
            color: COLOR.titulo,
          }}
        >
          {t.lineas.map((linea, i) => (
            <Entra key={i} retraso={9 + i * 4} distancia={24}>
              {linea}
              {i === t.lineas.length - 1 ? <OrbePunto /> : null}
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
