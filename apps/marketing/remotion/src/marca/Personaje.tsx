// Personaje de Ulises (ilustración, 2026-12): presenta el reel cuando él no graba. Escena "presentador":
// arriba un cartel con la frase, abajo el personaje que respira y mueve la boca con la voz.
// La boca se anima superponiendo dos dibujos (media y abierta) sobre la ilustración, al ritmo de los
// tiempos de cada palabra (`audio.palabras`). Sin voz, queda con la boca cerrada.
import React from "react";
import { Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import type { Audio, Presentador as PresentadorT } from "../guion/tipos";
import { Entra } from "./animacion";
import { bocaEn, pestanea } from "./boca";
import { useEscena } from "./contexto";
import { segmentarEnfasis } from "./enfasis";
import { VIDRIO } from "./Motion";
import { COLOR, FUENTE, textoAcento } from "./tokens";

// Ilustración recortada (796x1657) y dónde va la boca dentro de ella.
const IMG = { ancho: 796, alto: 1657 };
// Poses (generadas aparte con el mismo personaje, mismo encuadre entre sí): 648x1078, con la boca ya en su gesto.
const POSE = { ancho: 648, alto: 1078 };
export type Pose = "neutral" | "senala" | "sorprendido" | "pulgar" | "pensativo" | "risa";
export type RangoPersonaje = { desde: number; hasta: number; pose?: Pose };
const BOCA = { x: 440, y: 580, ancho: 160, alto: 80 };
const OJOS = { x: 410, y: 365, ancho: 290, alto: 120 };
/** El personaje en la parte de abajo del reel, entre `desde` y `hasta` (cuadros del reel). */
export const Personaje: React.FC<{ audio?: Audio; rangos: RangoPersonaje[] }> = ({ audio, rangos }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const { layout } = useEscena();
  const rango = rangos.find((r) => frame >= r.desde && frame < r.hasta);
  if (!rango) return null;
  const { desde, hasta } = rango;
  const pose = rango.pose && rango.pose !== "neutral" ? rango.pose : null;
  const entra = spring({ frame: frame - desde, fps, config: { damping: 16, mass: 0.9 } });
  const sale = interpolate(frame, [hasta - 8, hasta], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const t = frame / fps;
  const boca = audio ? bocaEn(audio.palabras, t, fps) : "cerrada";
  const altoPj = Math.round(layout.alto * 0.6);
  const img = pose ? POSE : IMG;
  const escala = altoPj / img.alto;
  const respira = 1 + 0.006 * Math.sin(t * 2.4);
  const habla = boca === "abierta" ? -4 : boca === "media" ? -2 : 0;
  // Con pose la boca ya está en su gesto: el habla se marca con un pulso chico al ritmo de la voz.
  const pulso = pose && boca !== "cerrada" ? 1.012 : 1;
  return (
    <div
      style={{
        position: "absolute",
        left: (layout.ancho - img.ancho * escala) / 2,
        top: layout.alto - altoPj + 40 + (1 - entra) * 260 + sale * 300 + habla,
        width: img.ancho * escala,
        height: altoPj,
        opacity: Math.min(1, entra * 1.4) * (1 - sale),
        transform: `scale(${respira * pulso})`,
        transformOrigin: "50% 100%",
        filter: "drop-shadow(0 30px 80px rgba(0,0,0,0.6))",
        // La ilustración corta el brazo en el borde izquierdo: se esfuma para que no se vea el corte.
        WebkitMaskImage: "linear-gradient(to right, transparent 0%, black 16%)",
        maskImage: "linear-gradient(to right, transparent 0%, black 16%)",
      }}
    >
      {pose ? (
        <Img src={staticFile(`personaje/${pose}.webp`)} style={{ width: POSE.ancho * escala, height: POSE.alto * escala }} />
      ) : (
        <div style={{ position: "relative", width: IMG.ancho, height: IMG.alto, transform: `scale(${escala})`, transformOrigin: "0 0" }}>
          <Img src={staticFile("personaje/personaje.webp")} style={{ width: IMG.ancho, height: IMG.alto }} />
          {pestanea(frame - desde, fps) ? (
            <Img
              src={staticFile("personaje/ojos-cerrados.png")}
              style={{ position: "absolute", left: OJOS.x, top: OJOS.y, width: OJOS.ancho, height: OJOS.alto }}
            />
          ) : null}
          {boca !== "cerrada" ? (
            <Img
              src={staticFile(`personaje/boca-${boca}.png`)}
              style={{ position: "absolute", left: BOCA.x, top: BOCA.y, width: BOCA.ancho, height: BOCA.alto }}
            />
          ) : null}
        </div>
      )}
    </div>
  );
};

/** Escena "presentador": el cartel de arriba (el personaje lo dibuja el Reel, sobre todas las capas). */
export const Presentador: React.FC<{ e: PresentadorT }> = ({ e }) => {
  const { layout } = useEscena();
  const segs = segmentarEnfasis([e.texto])[0];
  const largo = e.texto.replace(/\*/g, "").length;
  const size = largo <= 30 ? 84 : largo <= 60 ? 70 : 58;
  return (
    <div style={{ position: "absolute", left: layout.margen, right: layout.margen, top: layout.contenidoTop, display: "flex", flexDirection: "column", gap: 24 }}>
      {e.chico ? (
        <Entra style={{ fontFamily: FUENTE.mono, fontSize: 32, color: COLOR.etiqueta, letterSpacing: "0.02em" }}>{e.chico}</Entra>
      ) : null}
      <Entra retraso={4}>
        <div style={{ ...VIDRIO, padding: "38px 44px", fontFamily: FUENTE.sans, fontWeight: 500, fontSize: size, lineHeight: 1.05, letterSpacing: "-0.035em", color: COLOR.titulo }}>
          {segs.map((s, i) =>
            s.enfasis ? (
              <span key={i} style={{ fontFamily: FUENTE.serif, fontStyle: "italic", fontWeight: 400, ...textoAcento }}>{s.texto}</span>
            ) : (
              <span key={i}>{s.texto}</span>
            ),
          )}
        </div>
      </Entra>
    </div>
  );
};
