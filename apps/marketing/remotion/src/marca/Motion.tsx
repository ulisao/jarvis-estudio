// Escenas animadas de los reels con voz (2026-12, estilo "motion explainer"): un número que cuenta,
// una frase que entra palabra por palabra, una tarjeta de interfaz, barras que crecen y una
// comparación. Misma marca que el resto: ink, texto hueso, el degradé solo como acento.
import React from "react";
import { Easing, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { Barras as BarrasT, Comparacion as ComparacionT, Frase as FraseT, Numero as NumeroT, Tarjeta as TarjetaT, Tono } from "../guion/tipos";
import { Entra, useEntrada } from "./animacion";
import { useEscena } from "./contexto";
import { segmentarEnfasis } from "./enfasis";
import { COLOR, FUENTE, MOVIMIENTO, PILDORA, textoAcento } from "./tokens";

export const TONO: Record<Tono, string> = { neutro: COLOR.titulo, pierde: "#ff8c9a", gana: "#86e3a9" };
export const VIDRIO: React.CSSProperties = {
  background: "linear-gradient(160deg, rgba(255,255,255,0.09), rgba(255,255,255,0.03))",
  border: "2px solid rgba(255,255,255,0.12)",
  borderRadius: 44,
  boxShadow: "0 40px 120px rgba(0,0,0,0.55), inset 0 1px 0 rgba(255,255,255,0.08)",
};

/** Centra el contenido en la banda útil del reel (entre la fila de arriba y los subtítulos). */
export const Centro: React.FC<{ children: React.ReactNode; gap?: number }> = ({ children, gap = 40 }) => {
  const { layout } = useEscena();
  return (
    <div
      style={{
        position: "absolute",
        left: layout.margen,
        right: layout.margen,
        top: layout.contenidoTop,
        height: layout.contenidoBottom - layout.contenidoTop,
        display: "flex",
        flexDirection: "column",
        justifyContent: "center",
        gap,
      }}
    >
      {children}
    </div>
  );
};

export function formatear(n: number, decimales = 0): string {
  const fijo = Math.abs(n).toFixed(decimales);
  const [entero, dec] = fijo.split(".");
  const miles = entero.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  return `${n < 0 ? "-" : ""}${miles}${dec ? `,${dec}` : ""}`;
}

/** Texto con *énfasis*: las palabras marcadas van en serif itálica con el degradé. */
export const ConEnfasis: React.FC<{ texto: string }> = ({ texto }) => (
  <>
    {segmentarEnfasis([texto])[0].map((s, i) =>
      s.enfasis ? (
        <span key={i} style={{ fontFamily: FUENTE.serif, fontStyle: "italic", fontWeight: 400, ...textoAcento }}>
          {s.texto}
        </span>
      ) : (
        <React.Fragment key={i}>{s.texto}</React.Fragment>
      ),
    )}
  </>
);

// --- número que cuenta ---------------------------------------------------------------------------

export const Numero: React.FC<{ e: NumeroT }> = ({ e }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const desde = e.desde ?? 0;
  const decimales = Number.isInteger(e.valor) && Number.isInteger(desde) ? 0 : 1;
  const v = interpolate(frame, [6, 6 + fps * 1.3], [desde, e.valor], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.out(Easing.cubic),
  });
  const texto = `${e.prefijo ?? ""}${formatear(v, decimales)}${e.sufijo ?? ""}`;
  const largo = `${e.prefijo ?? ""}${formatear(e.valor, decimales)}${e.sufijo ?? ""}`.length;
  const size = Math.max(110, Math.min(230, Math.floor(1500 / Math.max(largo, 1))));
  const pulso = spring({ frame: frame - (6 + fps * 1.3), fps, config: { damping: 12, mass: 0.6 } });
  return (
    <Centro gap={34}>
      {e.antes ? (
        <Entra style={{ fontFamily: FUENTE.sans, fontWeight: 500, fontSize: 64, lineHeight: 1.1, color: COLOR.cuerpo, letterSpacing: "-0.02em" }}>
          <ConEnfasis texto={e.antes} />
        </Entra>
      ) : null}
      <Entra retraso={3}>
        <div
          style={{
            fontFamily: FUENTE.sans,
            fontWeight: 600,
            fontSize: size,
            lineHeight: 0.95,
            letterSpacing: "-0.05em",
            fontVariantNumeric: "tabular-nums",
            color: TONO[e.tono ?? "neutro"],
            transform: `scale(${1 + 0.04 * Math.sin(Math.min(pulso, 1) * Math.PI)})`,
            transformOrigin: "left center",
            whiteSpace: "nowrap",
          }}
        >
          {texto}
        </div>
      </Entra>
      {e.despues ? (
        <Entra retraso={Math.round(fps * 1.1)} style={{ fontFamily: FUENTE.sans, fontSize: 54, lineHeight: 1.2, color: COLOR.titulo, letterSpacing: "-0.02em" }}>
          <ConEnfasis texto={e.despues} />
        </Entra>
      ) : null}
    </Centro>
  );
};

// --- frase palabra por palabra ---------------------------------------------------------------------

export const Frase: React.FC<{ e: FraseT }> = ({ e }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const efecto = e.efecto ?? "palabras";
  const palabras: { w: string; enfasis: boolean }[] = [];
  for (const seg of segmentarEnfasis([e.texto])[0]) {
    for (const w of seg.texto.split(/\s+/).filter(Boolean)) palabras.push({ w, enfasis: seg.enfasis });
  }
  const largo = e.texto.replace(/\*/g, "").length;
  const size = largo <= 28 ? 132 : largo <= 50 ? 112 : 92;
  const serif = { fontFamily: FUENTE.serif, fontStyle: "italic", fontWeight: 400, ...textoAcento } as const;
  // "escala": el bloque entra grande y desenfocado y se asienta con la curva firma.
  const asienta = interpolate(frame, [2, 2 + MOVIMIENTO.entrada + 6], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: MOVIMIENTO.firma,
  });
  const bloque: React.CSSProperties =
    efecto === "escala"
      ? {
          opacity: Math.min(1, asienta * 1.6),
          transform: `scale(${1.32 - 0.32 * asienta})`,
          transformOrigin: "left center",
          filter: `blur(${(1 - asienta) * 14}px)`,
          letterSpacing: `${-0.01 - 0.035 * asienta}em`,
        }
      : { letterSpacing: "-0.045em" };
  return (
    <Centro gap={44}>
      {e.chico ? (
        <Entra style={{ fontFamily: FUENTE.mono, fontSize: 34, color: COLOR.etiqueta, letterSpacing: "0.02em" }}>{e.chico}</Entra>
      ) : null}
      <div style={{ fontFamily: FUENTE.sans, fontWeight: 500, fontSize: size, lineHeight: 1.0, color: COLOR.titulo, ...bloque }}>
        {palabras.map((p, i) => {
          if (efecto === "mascara") {
            // Cada palabra sube desde atrás de su propia máscara (se lee como líneas que se revelan).
            const s = interpolate(frame, [3 + i * 2, 3 + i * 2 + MOVIMIENTO.entrada], [0, 1], {
              extrapolateLeft: "clamp",
              extrapolateRight: "clamp",
              easing: MOVIMIENTO.firma,
            });
            return (
              <span key={i} style={{ display: "inline-block", overflow: "hidden", verticalAlign: "top", marginRight: "0.24em", paddingBottom: "0.08em" }}>
                <span style={{ display: "inline-block", transform: `translateY(${(1 - s) * 112}%)`, ...(p.enfasis ? serif : {}) }}>{p.w}</span>
              </span>
            );
          }
          const s =
            efecto === "escala"
              ? 1
              : spring({ frame: frame - 4 - i * 3, fps, config: { damping: 200 }, durationInFrames: 10 });
          return (
            <span
              key={i}
              style={{
                display: "inline-block",
                marginRight: "0.24em",
                opacity: s,
                transform: `translateY(${(1 - s) * 40}px)`,
                ...(p.enfasis ? serif : {}),
              }}
            >
              {p.w}
            </span>
          );
        })}
      </div>
    </Centro>
  );
};

// --- tarjeta de interfaz -----------------------------------------------------------------------------

export const Tarjeta: React.FC<{ e: TarjetaT }> = ({ e }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const sube = spring({ frame: frame - 4, fps, config: { damping: 18, mass: 0.8 } });
  const filas = e.filas ?? [];
  const finFilas = 14 + filas.length * 6;
  const pop = spring({ frame: frame - finFilas - 4, fps, config: { damping: 11, mass: 0.7 } });
  return (
    <Centro gap={56}>
      {e.arriba ? (
        <Entra style={{ fontFamily: FUENTE.sans, fontWeight: 500, fontSize: 76, lineHeight: 1.02, letterSpacing: "-0.04em", color: COLOR.titulo }}>
          <ConEnfasis texto={e.arriba} />
        </Entra>
      ) : null}
      <div
        style={{
          ...VIDRIO,
          padding: "52px 56px",
          opacity: Math.min(1, sube * 1.4),
          transform: `translateY(${(1 - sube) * 260}px) rotate(${(1 - sube) * -4}deg)`,
        }}
      >
        {e.encabezado ? (
          <div style={{ display: "flex", alignItems: "center", gap: 16, fontFamily: FUENTE.mono, fontSize: 30, color: COLOR.etiqueta, marginBottom: 22 }}>
            <span style={{ width: 16, height: 16, borderRadius: 8, background: PILDORA.gradiente }} />
            {e.encabezado}
          </div>
        ) : null}
        <div style={{ fontFamily: FUENTE.sans, fontWeight: 600, fontSize: 64, lineHeight: 1.05, letterSpacing: "-0.035em", color: TONO[e.tono ?? "neutro"] }}>
          {e.titulo}
        </div>
        {filas.length ? (
          <div style={{ marginTop: 34 }}>
            {filas.map((f, i) => (
              <Entra
                key={i}
                retraso={14 + i * 6}
                distancia={18}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "baseline",
                  gap: 24,
                  padding: "24px 0",
                  borderTop: "2px solid rgba(255,255,255,0.08)",
                  fontFamily: FUENTE.sans,
                  fontSize: 42,
                }}
              >
                <span style={{ color: COLOR.cuerpo }}>{f.etiqueta}</span>
                <span style={{ color: COLOR.titulo, fontWeight: 600, fontVariantNumeric: "tabular-nums" }}>{f.valor}</span>
              </Entra>
            ))}
          </div>
        ) : null}
        {e.destacado ? (
          <div
            style={{
              marginTop: 36,
              display: "inline-block",
              padding: "18px 34px",
              borderRadius: PILDORA.radio,
              background: PILDORA.gradiente,
              boxShadow: PILDORA.brillo,
              color: COLOR.oscuro,
              fontFamily: FUENTE.sans,
              fontWeight: 600,
              fontSize: 42,
              opacity: Math.min(1, pop),
              transform: `scale(${0.6 + 0.4 * pop})`,
              transformOrigin: "left center",
            }}
          >
            {e.destacado}
          </div>
        ) : null}
      </div>
    </Centro>
  );
};

// --- barras -------------------------------------------------------------------------------------------

export const Barras: React.FC<{ e: BarrasT }> = ({ e }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const max = Math.max(...e.barras.map((b) => b.valor), 1);
  const alto = 640;
  const fin = 10 + e.barras.length * 4 + 16;
  const totalP = useEntrada(fin, 12);
  return (
    <Centro gap={60}>
      <Entra style={{ fontFamily: FUENTE.sans, fontWeight: 500, fontSize: 84, lineHeight: 1.02, letterSpacing: "-0.04em", color: COLOR.titulo }}>
        <ConEnfasis texto={e.titulo} />
      </Entra>
      <div style={{ ...VIDRIO, padding: "48px 40px 32px" }}>
        <div style={{ display: "flex", alignItems: "flex-end", gap: 22, height: alto }}>
          {e.barras.map((b, i) => {
            const p = spring({ frame: frame - 10 - i * 4, fps, config: { damping: 200 }, durationInFrames: 22 });
            const ultima = i === e.barras.length - 1;
            return (
              <div key={i} style={{ flex: 1, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "flex-end", height: "100%" }}>
                <div
                  style={{
                    width: "100%",
                    height: Math.max(8, (b.valor / max) * (alto - 20) * p),
                    borderRadius: "18px 18px 6px 6px",
                    background: ultima ? PILDORA.gradiente : "rgba(238,235,229,0.22)",
                    boxShadow: ultima ? PILDORA.brillo : undefined,
                  }}
                />
              </div>
            );
          })}
        </div>
        <div style={{ display: "flex", gap: 22, marginTop: 20 }}>
          {e.barras.map((b, i) => (
            <div key={i} style={{ flex: 1, textAlign: "center", fontFamily: FUENTE.mono, fontSize: 26, color: COLOR.etiqueta, whiteSpace: "nowrap", overflow: "hidden" }}>
              {b.etiqueta}
            </div>
          ))}
        </div>
      </div>
      {e.total ? (
        <div style={{ alignSelf: "flex-start", opacity: totalP, transform: `scale(${0.7 + 0.3 * totalP})`, transformOrigin: "left center", padding: "20px 38px", borderRadius: PILDORA.radio, background: PILDORA.fondo, border: PILDORA.borde, fontFamily: FUENTE.sans, fontWeight: 600, fontSize: 54, color: COLOR.titulo }}>
          {e.total}
        </div>
      ) : null}
    </Centro>
  );
};

// --- comparación --------------------------------------------------------------------------------------

const Columna: React.FC<{ titulo: string; items: string[]; buena: boolean; retraso: number }> = ({ titulo, items, buena, retraso }) => (
  <Entra
    retraso={retraso}
    distancia={60}
    style={{
      ...VIDRIO,
      flex: 1,
      padding: "40px 34px",
      ...(buena ? { border: "2px solid rgba(229,154,217,0.55)", boxShadow: `${PILDORA.brillo}, 0 40px 120px rgba(0,0,0,0.55)` } : { opacity: 0.8 }),
    }}
  >
    <div style={{ fontFamily: FUENTE.sans, fontWeight: 600, fontSize: 46, letterSpacing: "-0.03em", color: buena ? COLOR.titulo : COLOR.cuerpo, marginBottom: 20 }}>
      {titulo}
    </div>
    {items.map((it, i) => (
      <Entra key={i} retraso={retraso + 8 + i * 5} distancia={14} style={{ display: "flex", gap: 14, padding: "16px 0", borderTop: "2px solid rgba(255,255,255,0.07)", fontFamily: FUENTE.sans, fontSize: 34, lineHeight: 1.25, color: buena ? COLOR.titulo : COLOR.cuerpo }}>
        <span style={{ color: buena ? TONO.gana : TONO.pierde, fontWeight: 700 }}>{buena ? "✓" : "✕"}</span>
        <span>{it}</span>
      </Entra>
    ))}
  </Entra>
);

export const Comparacion: React.FC<{ e: ComparacionT }> = ({ e }) => (
  <Centro gap={56}>
    <Entra style={{ fontFamily: FUENTE.sans, fontWeight: 500, fontSize: 84, lineHeight: 1.02, letterSpacing: "-0.04em", color: COLOR.titulo }}>
      <ConEnfasis texto={e.titulo} />
    </Entra>
    <div style={{ display: "flex", gap: 24, alignItems: "stretch" }}>
      <Columna titulo={e.izquierda.titulo} items={e.izquierda.items} buena={false} retraso={6} />
      <Columna titulo={e.derecha.titulo} items={e.derecha.items} buena retraso={16} />
    </div>
  </Centro>
);
