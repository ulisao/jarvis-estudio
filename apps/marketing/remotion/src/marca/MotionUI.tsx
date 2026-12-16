// Escenas de "product motion" de los reels (2026-12): un chat de WhatsApp que se escribe solo, los
// pasos de un proceso que se encienden, una web o sistema en una ventana de navegador (con cursor y
// clic) y una lista de tareas que se tachan o se tildan. Misma marca que Motion.tsx: ink, texto
// hueso, vidrio, el degradé solo como acento y la curva firma de DESIGN.md.
import React from "react";
import { Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import type { Chat as ChatT, Lista as ListaT, Navegador as NavegadorT, Pasos as PasosT } from "../guion/tipos";
import { Entra } from "./animacion";
import { useEscena } from "./contexto";
import { Centro, ConEnfasis, VIDRIO } from "./Motion";
import { COLOR, ESTADO, FUENTE, MOVIMIENTO, PILDORA } from "./tokens";
import { useDimensiones } from "./useDimensiones";

const BARRA_NAVEGADOR = 90;
const ALTO_MAX_NAVEGADOR = 1060;

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

/** 0..1 con la curva firma entre `desde` y `desde + dur`. */
function firma(frame: number, desde: number, dur: number = MOVIMIENTO.entrada): number {
  return interpolate(frame, [desde, desde + dur], [0, 1], { ...clamp, easing: MOVIMIENTO.firma });
}

/** Duración útil de la escena en frames (en el Studio sin contexto: 4 s). */
function useDuracion(): number {
  const { duracionFrames } = useEscena();
  const { fps } = useVideoConfig();
  return duracionFrames ?? fps * 4;
}

/**
 * Reparte `n` momentos en la escena: el primero en `inicio` y el último antes del 75 % de la
 * duración, con un paso entre `min` y `max` frames.
 */
function escalones(n: number, duracion: number, inicio: number, min: number, max: number): number[] {
  const paso = n > 1 ? Math.max(min, Math.min(max, (duracion * 0.75 - inicio) / (n - 1))) : 0;
  return Array.from({ length: n }, (_, i) => Math.round(inicio + i * paso));
}

const Titulo: React.FC<{ texto: string; size?: number }> = ({ texto, size = 80 }) => (
  <Entra style={{ fontFamily: FUENTE.sans, fontWeight: 500, fontSize: size, lineHeight: 1.02, letterSpacing: "-0.04em", color: COLOR.titulo }}>
    <ConEnfasis texto={texto} />
  </Entra>
);

const PuntoVivo: React.FC<{ size?: number }> = ({ size = 14 }) => (
  <span style={{ width: size, height: size, borderRadius: size, background: ESTADO.gana, boxShadow: `0 0 ${size}px ${ESTADO.gana}` }} />
);

// --- chat ----------------------------------------------------------------------------------------

const Escribiendo: React.FC<{ frame: number }> = ({ frame }) => (
  <div style={{ display: "flex", gap: 10, padding: "26px 30px", borderRadius: 30, background: "rgba(157,130,255,0.14)", border: "2px solid rgba(157,130,255,0.32)" }}>
    {[0, 1, 2].map((i) => (
      <span
        key={i}
        style={{
          width: 14,
          height: 14,
          borderRadius: 7,
          background: COLOR.titulo,
          opacity: 0.35 + 0.65 * Math.max(0, Math.sin((frame / 4 - i * 0.9) % (Math.PI * 2))),
        }}
      />
    ))}
  </div>
);

export const Chat: React.FC<{ e: ChatT }> = ({ e }) => {
  const frame = useCurrentFrame();
  const duracion = useDuracion();
  const inicio = e.arriba ? 14 : 8;
  const momentos = escalones(e.mensajes.length, duracion, inicio, 12, 34);
  const tipeo = Math.min(MOVIMIENTO.tipeo, Math.max(6, (momentos[1] ?? 30) - (momentos[0] ?? 0) - 4));
  // El negocio "escribe" antes de contestar: su burbuja aparece `tipeo` frames después.
  const aparece = momentos.map((m, i) => (e.mensajes[i].de === "negocio" && i > 0 ? m + tipeo : m));
  const escribiendo = e.mensajes.findIndex((m, i) => m.de === "negocio" && i > 0 && frame >= momentos[i] && frame < aparece[i]);
  return (
    <Centro gap={48}>
      {e.arriba ? <Titulo texto={e.arriba} size={72} /> : null}
      <Entra retraso={2} distancia={80} style={{ ...VIDRIO, padding: "34px 34px 40px", borderRadius: 48 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 18, paddingBottom: 26, marginBottom: 28, borderBottom: `2px solid ${COLOR.linea}` }}>
          <span style={{ width: 64, height: 64, borderRadius: 32, background: PILDORA.gradiente, boxShadow: PILDORA.brillo }} />
          <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            <span style={{ fontFamily: FUENTE.sans, fontWeight: 600, fontSize: 38, color: COLOR.titulo, letterSpacing: "-0.02em" }}>
              {e.encabezado ?? "WhatsApp"}
            </span>
            <span style={{ display: "flex", alignItems: "center", gap: 10, fontFamily: FUENTE.mono, fontSize: 24, color: COLOR.etiqueta, textTransform: "uppercase", letterSpacing: "0.1em" }}>
              <PuntoVivo size={11} /> en línea
            </span>
          </div>
        </div>
        <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
          {e.mensajes.map((m, i) => {
            const p = firma(frame, aparece[i], 14);
            if (p <= 0) return null;
            const negocio = m.de === "negocio";
            return (
              <div
                key={i}
                style={{
                  alignSelf: negocio ? "flex-end" : "flex-start",
                  maxWidth: "82%",
                  opacity: p,
                  transform: `translateY(${(1 - p) * 30}px) scale(${0.92 + 0.08 * p})`,
                  transformOrigin: negocio ? "right bottom" : "left bottom",
                  padding: "22px 28px",
                  borderRadius: negocio ? "30px 30px 8px 30px" : "30px 30px 30px 8px",
                  background: negocio ? "rgba(157,130,255,0.16)" : COLOR.fondoAlt2,
                  border: negocio ? "2px solid rgba(157,130,255,0.34)" : `2px solid ${COLOR.linea}`,
                  fontFamily: FUENTE.sans,
                  fontSize: 38,
                  lineHeight: 1.25,
                  color: COLOR.titulo,
                }}
              >
                {m.texto}
                {m.hora ? (
                  <span style={{ display: "block", marginTop: 8, textAlign: "right", fontFamily: FUENTE.mono, fontSize: 22, color: COLOR.etiqueta }}>
                    {m.hora}
                    {negocio ? " ✓✓" : ""}
                  </span>
                ) : null}
              </div>
            );
          })}
          {escribiendo >= 0 ? (
            <div style={{ alignSelf: "flex-end" }}>
              <Escribiendo frame={frame} />
            </div>
          ) : null}
        </div>
      </Entra>
    </Centro>
  );
};

// --- pasos de un proceso -------------------------------------------------------------------------

export const Pasos: React.FC<{ e: PasosT }> = ({ e }) => {
  const frame = useCurrentFrame();
  const duracion = useDuracion();
  const momentos = escalones(e.pasos.length, duracion, 14, 10, 30);
  const ultimo = momentos[momentos.length - 1];
  const riel = interpolate(frame, [momentos[0], ultimo + 8], [0, 1], { ...clamp, easing: MOVIMIENTO.firma });
  const chip = firma(frame, ultimo + 14, 14);
  const NODO = 46;
  return (
    <Centro gap={56}>
      <Titulo texto={e.titulo} />
      <div style={{ position: "relative", paddingLeft: NODO + 40 }}>
        {/* riel: fondo tenue + tramo encendido con el degradé */}
        <div style={{ position: "absolute", left: NODO / 2 - 2, top: NODO / 2, bottom: NODO / 2, width: 4, background: COLOR.linea, borderRadius: 2 }} />
        <div
          style={{
            position: "absolute",
            left: NODO / 2 - 2,
            top: NODO / 2,
            width: 4,
            height: `calc((100% - ${NODO}px) * ${riel})`,
            background: "linear-gradient(180deg, #9d82ff, #ff8cc6 60%, #ffbd7f)",
            borderRadius: 2,
            boxShadow: "0 0 18px rgba(229,154,217,0.6)",
          }}
        />
        <div style={{ display: "flex", flexDirection: "column", gap: 44 }}>
          {e.pasos.map((p, i) => {
            const on = firma(frame, momentos[i], 12);
            const activo = frame >= momentos[i] && (i === e.pasos.length - 1 || frame < momentos[i + 1]);
            return (
              <div key={i} style={{ position: "relative", opacity: 0.28 + 0.72 * on, transform: `translateX(${(1 - on) * 30}px)` }}>
                <span
                  style={{
                    position: "absolute",
                    left: -(NODO + 40),
                    top: 4,
                    width: NODO,
                    height: NODO,
                    borderRadius: NODO,
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    fontFamily: FUENTE.mono,
                    fontSize: 22,
                    color: on > 0.5 ? COLOR.oscuro : COLOR.etiqueta,
                    background: on > 0.5 ? (activo ? PILDORA.gradiente : COLOR.titulo) : COLOR.fondoAlt2,
                    border: `2px solid ${on > 0.5 ? "transparent" : COLOR.linea}`,
                    boxShadow: activo ? PILDORA.brillo : undefined,
                    transform: `scale(${0.8 + 0.2 * on})`,
                  }}
                >
                  {String(i + 1).padStart(2, "0")}
                </span>
                <div style={{ fontFamily: FUENTE.sans, fontWeight: 500, fontSize: 52, lineHeight: 1.05, letterSpacing: "-0.03em", color: COLOR.titulo }}>
                  {p.titulo}
                </div>
                {p.detalle ? (
                  <div style={{ marginTop: 10, fontFamily: FUENTE.mono, fontSize: 28, lineHeight: 1.35, color: COLOR.cuerpo }}>{p.detalle}</div>
                ) : null}
              </div>
            );
          })}
        </div>
      </div>
      {e.automatico ? (
        <div
          style={{
            alignSelf: "flex-start",
            display: "flex",
            alignItems: "center",
            gap: 14,
            padding: "16px 30px",
            borderRadius: PILDORA.radio,
            background: PILDORA.fondo,
            border: PILDORA.borde,
            fontFamily: FUENTE.mono,
            fontSize: 28,
            letterSpacing: "0.12em",
            textTransform: "uppercase",
            color: COLOR.titulo,
            opacity: chip,
            transform: `scale(${0.8 + 0.2 * chip})`,
            transformOrigin: "left center",
          }}
        >
          <PuntoVivo /> Todo automático
        </div>
      ) : null}
    </Centro>
  );
};

// --- web o sistema en un navegador ----------------------------------------------------------------

const Cursor: React.FC<{ x: number; y: number; clic: number }> = ({ x, y, clic }) => (
  <svg
    width={54}
    height={54}
    viewBox="0 0 24 24"
    style={{ position: "absolute", left: x, top: y, transform: `scale(${1 - 0.15 * clic})`, filter: "drop-shadow(0 6px 14px rgba(0,0,0,0.6))" }}
  >
    <path d="M4 2 L4 19 L8.5 14.8 L11.6 21.4 L14.4 20.1 L11.3 13.6 L17.5 13.6 Z" fill={COLOR.titulo} stroke={COLOR.oscuro} strokeWidth={1.2} strokeLinejoin="round" />
  </svg>
);

export const Navegador: React.FC<{ e: NavegadorT }> = ({ e }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const duracion = useDuracion();
  const { layout } = useEscena();
  const ancho = layout.ancho - 2 * layout.margen;
  // La captura va SIEMPRE entera a lo ancho (antes `cover` en una ventana alta recortaba los
  // costados de las capturas apaisadas: 2026-12-15, "Ulisao" salía cortado). Si es más alta que la
  // ventana, se recorre de arriba abajo; si es más baja, la ventana se achica a su medida.
  const dim = useDimensiones(e.imagen ? staticFile(e.imagen) : undefined);
  const altoImagen = dim ? Math.round((ancho * dim.h) / dim.w) : ALTO_MAX_NAVEGADOR - BARRA_NAVEGADOR;
  const altoVisible = Math.min(altoImagen, ALTO_MAX_NAVEGADOR - BARRA_NAVEGADOR);
  const altoVentana = e.imagen ? BARRA_NAVEGADOR + altoVisible : undefined;
  // La ventana entra inclinada y se endereza (perspectiva), como si se apoyara en la pantalla.
  const entra = firma(frame, 2, 26);
  const filas = e.filas ?? [];
  const finFilas = 22 + filas.length * MOVIMIENTO.escalon;
  // Cursor: aparece, viaja al botón y hace clic cerca del 70 % de la escena.
  const tClic = Math.max(finFilas + 22, Math.round(duracion * 0.7));
  const viaje = firma(frame, tClic - 20, 20);
  const clic = spring({ frame: frame - tClic, fps, config: { damping: 14, mass: 0.5 }, durationInFrames: 12 });
  const pulso = frame >= tClic ? Math.sin(Math.min(1, (frame - tClic) / 10) * Math.PI) : 0;
  const desplaza = e.imagen ? interpolate(frame, [18, duracion], [0, 1], { ...clamp, easing: MOVIMIENTO.firma }) : 0;
  return (
    <Centro gap={48}>
      {e.arriba ? <Titulo texto={e.arriba} size={72} /> : null}
      <div style={{ perspective: 2200 }}>
        <div
          style={{
            ...VIDRIO,
            borderRadius: 34,
            overflow: "hidden",
            position: "relative",
            width: ancho,
            height: altoVentana,
            opacity: Math.min(1, entra * 1.5),
            transform: `translateY(${(1 - entra) * 140}px) rotateX(${(1 - entra) * 22}deg) scale(${0.94 + 0.06 * entra})`,
            transformOrigin: "center bottom",
          }}
        >
          {/* barra del navegador */}
          <div style={{ display: "flex", alignItems: "center", gap: 18, padding: "22px 26px", background: "rgba(255,255,255,0.04)", borderBottom: `2px solid ${COLOR.linea}` }}>
            <div style={{ display: "flex", gap: 10 }}>
              {[0, 1, 2].map((i) => (
                <span key={i} style={{ width: 16, height: 16, borderRadius: 8, background: COLOR.linea }} />
              ))}
            </div>
            <div style={{ flex: 1, padding: "12px 22px", borderRadius: 999, background: COLOR.fondo, border: `2px solid ${COLOR.linea}`, fontFamily: FUENTE.mono, fontSize: 26, color: COLOR.cuerpo, whiteSpace: "nowrap", overflow: "hidden" }}>
              <span style={{ color: COLOR.etiqueta }}>https://</span>
              {e.url.slice(0, Math.round(e.url.length * firma(frame, 10, 22)))}
            </div>
          </div>
          {e.imagen ? (
            <div style={{ position: "absolute", top: BARRA_NAVEGADOR, left: 0, right: 0, bottom: 0, overflow: "hidden" }}>
              <Img
                src={staticFile(e.imagen)}
                style={{
                  display: "block",
                  width: ancho,
                  height: altoImagen,
                  transform: `translateY(${-desplaza * (altoImagen - altoVisible)}px)`,
                }}
              />
            </div>
          ) : (
            <div style={{ padding: "48px 48px 56px", position: "relative" }}>
              {e.titulo ? (
                <Entra retraso={16} style={{ fontFamily: FUENTE.sans, fontWeight: 600, fontSize: 60, lineHeight: 1.04, letterSpacing: "-0.035em", color: COLOR.titulo, marginBottom: 18 }}>
                  {e.titulo}
                </Entra>
              ) : null}
              {filas.map((f, i) => (
                <Entra
                  key={i}
                  retraso={22 + i * MOVIMIENTO.escalon}
                  distancia={16}
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: 20,
                    padding: "22px 0",
                    borderTop: `2px solid ${COLOR.linea}`,
                    fontFamily: FUENTE.sans,
                    fontSize: 38,
                  }}
                >
                  <span style={{ color: COLOR.cuerpo }}>{f.etiqueta}</span>
                  <span style={{ padding: "8px 20px", borderRadius: 999, background: COLOR.fondoAlt2, color: COLOR.titulo, fontWeight: 600, fontVariantNumeric: "tabular-nums" }}>
                    {f.valor}
                  </span>
                </Entra>
              ))}
              {e.boton ? (
                <Entra retraso={finFilas} style={{ marginTop: 34 }}>
                  <div
                    style={{
                      display: "inline-flex",
                      alignItems: "center",
                      gap: 18,
                      padding: "20px 30px",
                      borderRadius: 10,
                      background: COLOR.titulo,
                      color: COLOR.oscuro,
                      fontFamily: FUENTE.sans,
                      fontWeight: 600,
                      fontSize: 38,
                      transform: `scale(${1 - 0.05 * pulso})`,
                      boxShadow: pulso > 0 ? PILDORA.brillo : undefined,
                    }}
                  >
                    <span style={{ width: 34, height: 34, borderRadius: 6, background: COLOR.oscuro, color: COLOR.titulo, display: "flex", alignItems: "center", justifyContent: "center", fontSize: 24 }}>
                      →
                    </span>
                    {e.boton}
                  </div>
                </Entra>
              ) : null}
              {e.boton && frame >= tClic - 26 ? (
                <Cursor
                  x={interpolate(viaje, [0, 1], [ancho - 120, 200])}
                  y={interpolate(viaje, [0, 1], [finFilas + 380, 150 + 100 * filas.length + (e.titulo ? 90 : 0)])}
                  clic={Math.min(1, clic) * (1 - Math.min(1, Math.max(0, (frame - tClic - 8) / 8)))}
                />
              ) : null}
            </div>
          )}
        </div>
      </div>
    </Centro>
  );
};

// --- lista de tareas que se tachan o se tildan ----------------------------------------------------

export const Lista: React.FC<{ e: ListaT }> = ({ e }) => {
  const frame = useCurrentFrame();
  const duracion = useDuracion();
  const tachar = (e.accion ?? "tachar") === "tachar";
  const n = e.items.length;
  // Primero aparecen todas (rápido); después se tachan/tildan de a una hasta el 80 % de la escena.
  const entradas = Array.from({ length: n }, (_, i) => 10 + i * MOVIMIENTO.escalon);
  const accion = escalones(n, duracion * 1.05, entradas[n - 1] + 16, 8, 24);
  return (
    <Centro gap={52}>
      <Titulo texto={e.titulo} />
      <div style={{ ...VIDRIO, padding: "20px 44px" }}>
        {e.items.map((it, i) => {
          const hecho = firma(frame, accion[i], 12);
          return (
            <Entra
              key={i}
              retraso={entradas[i]}
              distancia={18}
              style={{ display: "flex", alignItems: "center", gap: 26, padding: "26px 0", borderTop: i ? `2px solid ${COLOR.linea}` : undefined }}
            >
              <span
                style={{
                  flex: "none",
                  width: 46,
                  height: 46,
                  borderRadius: 10,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  border: `2px solid ${hecho > 0.5 && !tachar ? "transparent" : COLOR.bordeMarcado}`,
                  background: !tachar && hecho > 0.5 ? PILDORA.gradiente : "transparent",
                  color: tachar ? ESTADO.pierde : COLOR.oscuro,
                  fontSize: 30,
                  fontWeight: 700,
                  transform: `scale(${1 + 0.18 * Math.sin(hecho * Math.PI)})`,
                }}
              >
                {hecho > 0.5 ? (tachar ? "✕" : "✓") : ""}
              </span>
              <span style={{ position: "relative", fontFamily: FUENTE.sans, fontSize: 44, lineHeight: 1.15, letterSpacing: "-0.02em", color: tachar ? (hecho > 0.5 ? COLOR.etiqueta : COLOR.titulo) : COLOR.titulo }}>
                {it}
                {tachar ? (
                  <span
                    style={{
                      position: "absolute",
                      left: -4,
                      top: "54%",
                      height: 5,
                      width: `calc((100% + 8px) * ${hecho})`,
                      borderRadius: 3,
                      background: ESTADO.pierde,
                      boxShadow: `0 0 12px ${ESTADO.pierde}`,
                    }}
                  />
                ) : null}
              </span>
            </Entra>
          );
        })}
      </div>
    </Centro>
  );
};
