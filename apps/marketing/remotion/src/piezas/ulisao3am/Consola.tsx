import React, { useLayoutEffect, useRef, useState } from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { RESUMEN, lineaChat, type PasoLinea } from "./guion";
import { Pildora, WEB } from "./marca";
import { Orbe } from "./Orbe";

// The site's chat console (.console in sitio/css/estilos.css), scaled for a 1080 px reel.
const E = 2.3;
const ALTO_TYPING = Math.round(36 * E);
const GAP = Math.round(10 * E);

const linea = lineaChat();

const Puntos: React.FC = () => {
  const frame = useCurrentFrame();
  return (
    <div
      style={{
        display: "inline-flex",
        gap: 5 * E,
        padding: `${14 * E}px ${16 * E}px`,
        background: WEB.ink3,
        border: `2px solid ${WEB.line}`,
        borderRadius: 16 * E,
        borderBottomLeftRadius: 6 * E,
      }}
    >
      {[0, 1, 2].map((i) => (
        <i
          key={i}
          style={{
            width: 6 * E,
            height: 6 * E,
            borderRadius: "50%",
            background: WEB.ash,
            opacity: interpolate((frame + 36 - i * 5) % 36, [0, 14, 29, 36], [0.25, 1, 0.25, 0.25]),
          }}
        />
      ))}
    </div>
  );
};

const Resumen: React.FC = () => (
  <div
    style={{
      border: `2px solid ${WEB.line2}`,
      borderRadius: 14 * E,
      background: WEB.ink2,
      overflow: "hidden",
    }}
  >
    <div
      style={{
        display: "flex",
        justifyContent: "space-between",
        padding: `${10 * E}px ${14 * E}px`,
        borderBottom: `2px solid ${WEB.line}`,
        fontFamily: WEB.mono,
        fontWeight: 500,
        fontSize: 11 * E,
        lineHeight: 1.3,
        letterSpacing: ".06em",
        textTransform: "uppercase",
        color: WEB.ash,
      }}
    >
      <span>Consulta para Ulises</span>
      <span>{RESUMEN.id}</span>
    </div>
    <div style={{ padding: `${4 * E}px ${14 * E}px ${8 * E}px` }}>
      {RESUMEN.filas.map(([k, v], i) => (
        <div
          key={k}
          style={{
            display: "grid",
            gridTemplateColumns: `${84 * E}px minmax(0,1fr)`,
            gap: 10 * E,
            padding: `${7 * E}px 0`,
            borderBottom: i === RESUMEN.filas.length - 1 ? 0 : `2px solid ${WEB.line}`,
            fontSize: 14 * E,
            lineHeight: 1.45,
          }}
        >
          <span style={{ fontFamily: WEB.mono, fontSize: 12 * E, lineHeight: 1.7, color: WEB.smoke }}>{k}</span>
          <span style={{ color: WEB.bone }}>{v}</span>
        </div>
      ))}
    </div>
  </div>
);

const Burbuja: React.FC<{ item: PasoLinea; refAltura: (el: HTMLDivElement | null) => void }> = ({
  item,
  refAltura,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const { paso, desde, visible } = item;
  const p = spring({ frame: frame - visible, fps, config: { damping: 200 }, durationInFrames: 9 });
  const tecleando = frame >= desde && frame < visible && paso.tipo === "ulisao";

  const cuerpo =
    paso.tipo === "resumen" ? (
      <Resumen />
    ) : (
      <div
        style={{
          width: "fit-content",
          maxWidth: "86%",
          marginLeft: paso.tipo === "cliente" ? "auto" : 0,
          padding: `${10 * E}px ${14 * E}px`,
          fontSize: 15 * E,
          lineHeight: 1.45,
          borderRadius: 16 * E,
          ...(paso.tipo === "ulisao"
            ? {
                background: WEB.ink3,
                border: `2px solid ${WEB.line}`,
                borderBottomLeftRadius: 6 * E,
                color: WEB.bone,
              }
            : { background: WEB.bone, color: WEB.ink, borderBottomRightRadius: 6 * E }),
        }}
      >
        {paso.texto}
      </div>
    );

  return (
    <div ref={refAltura} style={{ position: "relative" }}>
      <div style={{ opacity: p, transform: `translateY(${(1 - p) * 18}px)` }}>{cuerpo}</div>
      {tecleando ? (
        <div style={{ position: "absolute", left: 0, top: 0 }}>
          <Puntos />
        </div>
      ) : null}
    </div>
  );
};

/** Text being typed into the input, before it becomes a bubble. */
function textoEnInput(frame: number): string {
  for (const { paso, desde } of linea.pasos) {
    if (paso.tipo !== "cliente") continue;
    const fin = desde + paso.tipeo;
    if (frame >= desde && frame < fin + paso.pausa) {
      if (frame >= fin + paso.pausa - 1) return "";
      const n = Math.ceil(((frame - desde + 1) / paso.tipeo) * paso.texto.length);
      return paso.texto.slice(0, n);
    }
  }
  return "";
}

const Reloj: React.FC<{ frame: number }> = ({ frame }) => {
  // The conversation is sped up: the clock moves from 03:00 to 03:04 along the chat.
  const minuto = Math.floor(interpolate(frame, [0, linea.total], [0, 4.99], { extrapolateRight: "clamp" }));
  return (
    <span
      style={{
        fontFamily: WEB.mono,
        fontWeight: 500,
        fontSize: 11 * E,
        letterSpacing: ".08em",
        color: WEB.ash,
      }}
    >
      {`03:0${minuto}`}
    </span>
  );
};

export const Consola: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const alturas = useRef<(HTMLDivElement | null)[]>([]);
  const logRef = useRef<HTMLDivElement>(null);
  const [medidas, setMedidas] = useState<{ h: number[]; log: number }>({ h: [], log: 0 });

  // Bubble heights are stable once fonts load; keep them in state for the scroll maths.
  useLayoutEffect(() => {
    const h = alturas.current.map((el) => el?.offsetHeight ?? 0);
    const log = logRef.current?.clientHeight ?? 0;
    if (log !== medidas.log || h.some((v, i) => v !== medidas.h[i])) setMedidas({ h, log });
  }, [frame, medidas]);

  // Content height revealed so far, eased: this is what pushes the conversation up.
  let contenido = 0;
  linea.pasos.forEach((item, i) => {
    const h = medidas.h[i] ?? 0;
    const entra = (f: number) => spring({ frame: frame - f, fps, config: { damping: 200 }, durationInFrames: 9 });
    if (item.paso.tipo === "ulisao" && item.visible > item.desde) {
      contenido += entra(item.desde) * (ALTO_TYPING + GAP) + entra(item.visible) * (h - ALTO_TYPING);
    } else {
      contenido += entra(item.visible) * (h + GAP);
    }
  });
  const relleno = 18 * E;
  const scroll = Math.max(0, contenido + relleno - medidas.log);
  const tipeado = textoEnInput(frame);

  return (
    <div
      style={{
        position: "relative",
        display: "flex",
        flexDirection: "column",
        width: 960,
        height: 1340,
        background: WEB.ink,
        border: `2px solid ${WEB.line2}`,
        borderRadius: 24 * E,
        overflow: "hidden",
        boxShadow: "0 90px 200px -90px rgba(157,130,255,.35),inset 0 0 0 2px rgba(255,255,255,.02)",
        fontFamily: WEB.sans,
        color: WEB.bone,
      }}
    >
      <div
        style={{
          position: "relative",
          display: "grid",
          justifyItems: "center",
          gap: 2 * E,
          padding: `${14 * E}px ${16 * E}px`,
          borderBottom: `2px solid ${WEB.line}`,
          background: "radial-gradient(60% 90% at 50% 0%,rgba(157,130,255,.10),transparent 70%)",
          flex: "none",
        }}
      >
        <div style={{ position: "absolute", left: 14 * E, top: 14 * E }}>
          <Pildora color={WEB.live}>En línea</Pildora>
        </div>
        <div style={{ position: "absolute", right: 16 * E, top: 17 * E }}>
          <Reloj frame={frame} />
        </div>
        <Orbe tamano={210} puntos={420} radio={0.36} punto={2.6} />
        <div style={{ fontWeight: 600, fontSize: 17 * E, letterSpacing: "-.01em" }}>Ulisao</div>
        <div style={{ fontFamily: WEB.mono, fontSize: 11.5 * E, lineHeight: 1.3, color: WEB.smoke }}>
          Asistente automático · Estudio Baretta
        </div>
      </div>

      <div ref={logRef} style={{ position: "relative", flex: 1, minHeight: 0, overflow: "hidden" }}>
        <div
          style={{
            position: "absolute",
            left: 16 * E,
            right: 16 * E,
            top: relleno,
            display: "flex",
            flexDirection: "column",
            gap: GAP,
            transform: `translateY(${-scroll}px)`,
          }}
        >
          {linea.pasos.map((item, i) => (
            <Burbuja key={i} item={item} refAltura={(el) => (alturas.current[i] = el)} />
          ))}
        </div>
      </div>

      <div
        style={{
          flex: "none",
          display: "flex",
          gap: 8 * E,
          padding: 12 * E,
          borderTop: `2px solid ${WEB.line}`,
          background: WEB.ink2,
        }}
      >
        <div
          style={{
            flex: 1,
            minWidth: 0,
            height: 46 * E,
            display: "flex",
            alignItems: "center",
            padding: `0 ${14 * E}px`,
            background: WEB.ink3,
            border: `2px solid ${tipeado ? WEB.ash : WEB.line}`,
            borderRadius: 12 * E,
            fontSize: 15 * E,
            whiteSpace: "nowrap",
            overflow: "hidden",
            color: tipeado ? WEB.bone : WEB.smoke,
          }}
        >
          {tipeado || "Escribí acá"}
        </div>
        <div
          style={{
            flex: "none",
            display: "grid",
            placeItems: "center",
            width: 46 * E,
            height: 46 * E,
            borderRadius: 12 * E,
            background: WEB.bone,
            color: WEB.ink,
          }}
        >
          <svg width={18 * E} height={18 * E} viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
            <path d="M10 15.5v-11M5.5 9 10 4.5 14.5 9" />
          </svg>
        </div>
      </div>
    </div>
  );
};
