import React from "react";
import { Img, staticFile } from "remotion";
import { Entra } from "./animacion";
import { ChipDemo } from "./ChipDemo";
import { useEscena } from "./contexto";
import { Contenido, FilaAuto, Firma } from "./Marco";
import { COLOR, FUENTE } from "./tokens";
import { useDimensiones } from "./useDimensiones";
import type { Celular as CelularT } from "../guion/tipos";

const BISEL = 14;

/**
 * Phone mockup. Wide screenshots get a phone held sideways (island on the left)
 * so the screenshot stays readable instead of being cropped to a sliver.
 */
export const Celular: React.FC<{ e: CelularT }> = ({ e }) => {
  const { layout } = useEscena();
  const src = staticFile(e.imagen);
  const dim = useDimensiones(src);
  const horizontal = dim ? dim.w / dim.h > 1.1 : true;

  const anchoExterior = horizontal ? layout.anchoMedia - 40 : layout.esHistoria ? 480 : 400;
  const anchoPantalla = anchoExterior - 2 * BISEL;
  const altoPantalla = horizontal
    ? // Screen a bit taller than the screenshot: `cover` crops ~13% per side, which
      // removes the page margins around the captured panel (no inner bars).
      Math.round(anchoPantalla / Math.max(1.2, (dim ? dim.w / dim.h : 1.5) * 0.74))
    : Math.round((anchoPantalla * 16) / 9);
  const radio = horizontal ? 54 : 64;

  return (
    <>
      <FilaAuto />
      <Contenido>
        <div style={{ display: "flex", justifyContent: "center", position: "relative" }}>
          <Entra retraso={2} distancia={36} style={{ position: "relative" }}>
            <div
              style={{
                position: "absolute",
                inset: -60,
                borderRadius: 120,
                background: "radial-gradient(closest-side, rgba(118,94,196,0.38), rgba(118,94,196,0))",
              }}
            />
            <div
              style={{
                position: "relative",
                width: anchoExterior,
                padding: BISEL,
                borderRadius: radio + BISEL,
                background: "#0D0C14",
                border: "2px solid rgba(255,255,255,0.16)",
                boxShadow: "0 44px 110px rgba(0,0,0,0.5), 0 0 80px rgba(118,94,196,0.28)",
              }}
            >
              <div
                style={{
                  position: "relative",
                  width: anchoPantalla,
                  height: altoPantalla,
                  borderRadius: radio,
                  overflow: "hidden",
                  background: "#000",
                }}
              >
                <Img
                  src={src}
                  style={{
                    width: "100%",
                    height: "100%",
                    objectFit: "cover",
                    objectPosition: horizontal ? "center" : "top",
                    display: "block",
                  }}
                />
                {/* island */}
                <div
                  style={
                    horizontal
                      ? {
                          position: "absolute",
                          left: 14,
                          top: "50%",
                          width: 30,
                          height: 112,
                          marginTop: -56,
                          borderRadius: 20,
                          background: "#05040A",
                        }
                      : {
                          position: "absolute",
                          top: 14,
                          left: "50%",
                          width: 112,
                          height: 30,
                          marginLeft: -56,
                          borderRadius: 20,
                          background: "#05040A",
                        }
                  }
                />
              </div>
              <ChipDemo style={{ right: 36, top: -30 }} />
            </div>
          </Entra>
        </div>
        <Entra
          retraso={12}
          style={{
            marginTop: horizontal ? 84 : 64,
            fontFamily: FUENTE.sans,
            fontWeight: 500,
            fontSize: 58,
            lineHeight: 1.06,
            textWrap: "balance",
            letterSpacing: "-0.03em",
            color: COLOR.enfasis,
          }}
        >
          {e.texto}
        </Entra>
      </Contenido>
      <Firma />
    </>
  );
};
