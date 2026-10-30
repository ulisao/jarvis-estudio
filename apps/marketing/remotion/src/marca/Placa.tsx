import React from "react";
import { Entra } from "./animacion";
import { useEscena } from "./contexto";
import { Contenido, FilaAuto, Firma } from "./Marco";
import { ajustarTitulo } from "./texto";
import { COLOR, FUENTE } from "./tokens";
import type { Placa as PlacaT } from "../guion/tipos";

export const Placa: React.FC<{ e: PlacaT }> = ({ e }) => {
  const { layout } = useEscena();
  const ancho = layout.ancho - 2 * layout.margen;
  const items = e.items;
  const t = ajustarTitulo(e.titulo, {
    anchoPx: ancho,
    tracking: -0.04,
    maxLineas: 3,
    maxSize: items ? 116 : 140,
    minSize: 80,
  });
  const tamItem = !items ? 0 : items.length <= 3 ? 50 : items.length === 4 ? 44 : 40;

  return (
    <>
      <FilaAuto />
      <Contenido>
        <div
          style={{
            fontFamily: FUENTE.sans,
            fontWeight: 600,
            fontSize: t.size,
            lineHeight: 0.95,
            letterSpacing: "-0.04em",
            color: COLOR.titulo,
          }}
        >
          {t.lineas.map((linea, i) => (
            <Entra key={i} retraso={2 + i * 4} distancia={26}>
              {linea}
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
              fontFamily: FUENTE.mono,
              fontSize: 34,
              lineHeight: 1.55,
              color: COLOR.titulo,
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
                  gap: 28,
                  padding: "30px 0",
                  borderTop: `2px solid ${COLOR.linea}`,
                  borderBottom: i === items.length - 1 ? `2px solid ${COLOR.linea}` : undefined,
                }}
              >
                <span
                  style={{
                    fontFamily: FUENTE.mono,
                    fontSize: 24,
                    color: COLOR.numero,
                    width: 44,
                    flexShrink: 0,
                  }}
                >
                  {String(i + 1).padStart(2, "0")}
                </span>
                <span
                  style={{
                    fontFamily: FUENTE.sans,
                    fontWeight: 600,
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
