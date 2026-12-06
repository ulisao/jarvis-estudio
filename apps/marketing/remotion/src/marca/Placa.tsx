import { LineaConEnfasis, segmentarEnfasis } from "./enfasis";
import React from "react";
import { Entra } from "./animacion";
import { EtiquetaIlustrativa } from "./ChipDemo";
import { useEscena } from "./contexto";
import { Contenido, FilaAuto, Firma } from "./Marco";
import { ajustarTituloEnCaja } from "./texto";
import { COLOR, FUENTE, textoAcento } from "./tokens";
import type { Placa as PlacaT } from "../guion/tipos";

export const Placa: React.FC<{ e: PlacaT }> = ({ e }) => {
  const { layout, esReel, esDemo, indice } = useEscena();
  const carrusel = !esReel && !layout.esHistoria;
  const ancho = layout.ancho - 2 * layout.margen;
  const items = e.items;
  // Illustrative carousel slides carry the "Ejemplo ilustrativo" tag: rule at 290, title at 330.
  const ilustrativo = carrusel && esDemo;
  const top = carrusel ? (ilustrativo ? 330 : 290) : layout.topEditorial;
  const reserva = items ? 360 : e.texto ? (carrusel ? 300 : 240) : 0;
  const alto = esReel ? 560 : (carrusel ? 1150 : 1060) - top - reserva;
  const t = ajustarTituloEnCaja(e.titulo, {
    anchoPx: ancho,
    alto,
    tracking: -0.045,
    lineHeight: 1.02,
    maxSize: esReel ? (items ? 116 : 140) : carrusel ? 104 : 156,
    minSize: esReel ? 80 : 60,
  });
  const tamItem = !items ? 0 : items.length <= 3 ? 50 : items.length === 4 ? 44 : 40;

  return (
    <>
      <FilaAuto />
      {carrusel ? (
        <>
          <div
            style={{
              position: "absolute",
              right: 40,
              top: 150,
              fontFamily: FUENTE.sans,
              fontWeight: 500,
              fontSize: 520,
              letterSpacing: "-0.06em",
              lineHeight: 0.8,
              color: "rgba(221,216,208,0.045)",
            }}
          >
            {String(indice + 1).padStart(2, "0")}
          </div>
          {ilustrativo ? <EtiquetaIlustrativa /> : null}
          <div
            style={{
              position: "absolute",
              left: layout.margen,
              right: layout.margen,
              top: ilustrativo ? 290 : 250,
              borderTop: `2px solid ${COLOR.linea}`,
            }}
          />
        </>
      ) : null}
      <Contenido top={top}>
        <div
          style={{
            fontFamily: FUENTE.sans,
            fontWeight: 500,
            fontSize: t.size,
            lineHeight: esReel ? 0.95 : 1.02,
            letterSpacing: "-0.045em",
            color: COLOR.enfasis,
          }}
        >
          {segmentarEnfasis(t.lineas).map((segs, i) => (
            <Entra key={i} retraso={2 + i * 4} distancia={26}>
              <LineaConEnfasis segmentos={segs} />
            </Entra>
          ))}
        </div>

        {e.texto ? (
          <Entra
            retraso={3 + t.lineas.length * 4 + 2}
            style={{
              marginTop: 48,
              paddingTop: 44,
              borderTop: `2px solid ${COLOR.linea}`,
              fontFamily: FUENTE.sans,
              fontSize: esReel ? 37 : 33,
              lineHeight: 1.55,
              color: COLOR.cuerpo,
            }}
          >
            {e.texto}
          </Entra>
        ) : null}

        {items ? (
          <div style={{ marginTop: 52 }}>
            {items.map((item, i) => (
              <Entra
                key={i}
                retraso={3 + t.lineas.length * 4 + i * 5}
                distancia={16}
                style={{
                  display: "flex",
                  alignItems: "baseline",
                  gap: 18,
                  padding: "30px 0",
                  borderTop: `2px solid ${COLOR.linea}`,
                  borderBottom: i === items.length - 1 ? `2px solid ${COLOR.linea}` : undefined,
                }}
              >
                <span
                  style={{
                    fontFamily: FUENTE.sans,
                    fontWeight: 500,
                    fontSize: tamItem,
                    letterSpacing: "-0.04em",
                    lineHeight: 1.1,
                    flexShrink: 0,
                    ...textoAcento,
                  }}
                >
                  {i + 1}.
                </span>
                <span
                  style={{
                    fontFamily: FUENTE.sans,
                    fontWeight: 500,
                    fontSize: tamItem,
                    letterSpacing: "-0.03em",
                    lineHeight: 1.1,
                    color: COLOR.enfasis,
                  }}
                >
                  {item}
                </span>
              </Entra>
            ))}
          </div>
        ) : null}
      </Contenido>
      <Firma />
    </>
  );
};
