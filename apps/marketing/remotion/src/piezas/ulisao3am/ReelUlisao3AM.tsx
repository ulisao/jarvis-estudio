import React from "react";
import { AbsoluteFill, Sequence, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { Consola } from "./Consola";
import { FRAMES_CIERRE, FRAMES_GANCHO, FRAMES_PAGO, framesDelReel, lineaChat } from "./guion";
import { Acento, Etiqueta, FondoWeb, Marca, Pildora, WEB } from "./marca";
import { Orbe } from "./Orbe";

const SALIDA = 7;
// Instagram's interface covers the top and the bottom of a reel.
const SEGURO_ARRIBA = 170;
const SEGURO_ABAJO = 400;
const MARGEN = 60;

const Entra: React.FC<{ retraso?: number; distancia?: number; children: React.ReactNode }> = ({
  retraso = 0,
  distancia = 26,
  children,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = spring({ frame: frame - retraso, fps, config: { damping: 200 }, durationInFrames: 11 });
  return <div style={{ opacity: p, transform: `translateY(${(1 - p) * distancia}px)` }}>{children}</div>;
};

/** One scene: fades out over its last frames, except the closing one. */
const Escena: React.FC<{ duracion: number; final?: boolean; children: React.ReactNode }> = ({
  duracion,
  final,
  children,
}) => {
  const frame = useCurrentFrame();
  const opacity = final
    ? 1
    : interpolate(frame, [duracion - SALIDA, duracion], [1, 0], { extrapolateLeft: "clamp" });
  return <AbsoluteFill style={{ opacity }}>{children}</AbsoluteFill>;
};

const titulo: React.CSSProperties = {
  margin: 0,
  fontFamily: WEB.sans,
  fontWeight: 500,
  lineHeight: 0.98,
  letterSpacing: "-.045em",
  color: WEB.bone,
};

const ChipDemo: React.FC<{ texto?: string }> = ({ texto = "Demo" }) => (
  <Pildora color="#ffcf7a">{texto}</Pildora>
);

const Gancho: React.FC = () => (
  <AbsoluteFill style={{ padding: `${SEGURO_ARRIBA}px ${MARGEN}px ${SEGURO_ABAJO}px`, justifyContent: "space-between" }}>
    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
      <Marca />
      <ChipDemo />
    </div>
    <div>
      <Entra>
        <Etiqueta>03:00 · local cerrado</Etiqueta>
      </Entra>
      <Entra retraso={3}>
        <h1 style={{ ...titulo, fontSize: 136, marginTop: 40 }}>
          Tu negocio cierra,
          <br />
          <Acento>las consultas no.</Acento>
        </h1>
      </Entra>
    </div>
    <div />
  </AbsoluteFill>
);

const Chat: React.FC = () => (
  <AbsoluteFill style={{ alignItems: "center", paddingTop: SEGURO_ARRIBA - 40 }}>
    <Entra>
      <Consola />
    </Entra>
    <div style={{ marginTop: 30 }}>
      <ChipDemo texto="Demo · consulta inventada" />
    </div>
  </AbsoluteFill>
);

const Pago: React.FC = () => (
  <AbsoluteFill style={{ padding: `${SEGURO_ARRIBA}px ${MARGEN}px ${SEGURO_ABAJO}px`, justifyContent: "center" }}>
    <Entra distancia={14}>
      <div style={{ display: "flex", justifyContent: "center", marginBottom: 20 }}>
        <Orbe tamano={720} puntos={1500} />
      </div>
    </Entra>
    <Entra retraso={3}>
      <h2 style={{ ...titulo, fontSize: 104, lineHeight: 1.02, letterSpacing: "-.035em" }}>
        Vos dormís.
        <br />
        <Acento>La consulta queda lista.</Acento>
      </h2>
    </Entra>
    <Entra retraso={8}>
      <p style={{ margin: "34px 0 0", fontSize: 44, lineHeight: 1.35, color: WEB.ash, fontFamily: WEB.sans }}>
        Qué necesita, para qué negocio y cómo contactarlo.
      </p>
    </Entra>
  </AbsoluteFill>
);

const Cierre: React.FC = () => (
  <AbsoluteFill style={{ padding: `${SEGURO_ARRIBA}px ${MARGEN}px ${SEGURO_ABAJO}px`, justifyContent: "center" }}>
    <Entra>
      <Marca tamano={76} />
    </Entra>
    <Entra retraso={4}>
      <h2 style={{ ...titulo, fontSize: 128, marginTop: 70 }}>
        ¿Querés verlo
        <br />
        <Acento>funcionando?</Acento>
      </h2>
    </Entra>
    <Entra retraso={9}>
      <div
        style={{
          display: "inline-flex",
          alignItems: "center",
          gap: 26,
          marginTop: 64,
          height: 112,
          padding: "0 16px 0 44px",
          borderRadius: 12,
          background: WEB.bone,
          color: WEB.ink,
          fontFamily: WEB.sans,
          fontWeight: 500,
          fontSize: 44,
          letterSpacing: "-.01em",
        }}
      >
        Probalo con Ulisao
        <span
          style={{
            display: "grid",
            placeItems: "center",
            width: 80,
            height: 80,
            borderRadius: 9,
            background: WEB.ink,
            color: WEB.bone,
          }}
        >
          <svg width="38" height="38" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
            <path d="M3 8h10M9 4l4 4-4 4" />
          </svg>
        </span>
      </div>
    </Entra>
    <Entra retraso={13}>
      <p style={{ margin: "48px 0 0", fontFamily: WEB.mono, fontSize: 34, letterSpacing: ".02em", color: WEB.ash }}>
        estudiobaretta.com.ar
      </p>
    </Entra>
  </AbsoluteFill>
);

export const ReelUlisao3AM: React.FC = () => {
  const chat = lineaChat().total;
  const finChat = FRAMES_GANCHO + chat;
  return (
    <AbsoluteFill style={{ background: WEB.ink }}>
      <FondoWeb />
      <Sequence name="Gancho" durationInFrames={FRAMES_GANCHO}>
        <Escena duracion={FRAMES_GANCHO}>
          <Gancho />
        </Escena>
      </Sequence>
      <Sequence name="Chat" from={FRAMES_GANCHO} durationInFrames={chat}>
        <Escena duracion={chat}>
          <Chat />
        </Escena>
      </Sequence>
      <Sequence name="Pago" from={finChat} durationInFrames={FRAMES_PAGO}>
        <Escena duracion={FRAMES_PAGO}>
          <Pago />
        </Escena>
      </Sequence>
      <Sequence name="Cierre" from={finChat + FRAMES_PAGO} durationInFrames={FRAMES_CIERRE}>
        <Escena duracion={FRAMES_CIERRE} final>
          <Cierre />
        </Escena>
      </Sequence>
    </AbsoluteFill>
  );
};

export const FRAMES_REEL_ULISAO = framesDelReel();
