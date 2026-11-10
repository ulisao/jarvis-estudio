import React, { useLayoutEffect, useMemo, useRef } from "react";
import { useCurrentFrame, useVideoConfig } from "remotion";

// Frame-driven port of the site's particle orb (class Orb in sitio/js/ulisao.js):
// same sphere and colors, with a seeded RNG so every render gives the same frames.
const TAU = Math.PI * 2;
const BONE = "rgb(238,235,229)";

const ESPECTRO = (() => {
  const st = [
    [127, 230, 255],
    [110, 150, 255],
    [157, 130, 255],
    [255, 140, 198],
    [255, 189, 127],
  ];
  const out: string[] = [];
  for (let i = 0; i < 96; i++) {
    const x = (i / 96) * st.length;
    const k = Math.floor(x);
    const f = x - k;
    const a = st[k % st.length];
    const b = st[(k + 1) % st.length];
    out.push(`rgb(${a.map((v, c) => Math.round(v + (b[c] - v) * f)).join(",")})`);
  }
  return out;
})();

function semillas(n: number): Float32Array {
  // mulberry32
  let s = 0x3a7f21;
  const azar = () => {
    s = (s + 0x6d2b79f5) | 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const P = new Float32Array(n * 4);
  const ga = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < n; i++) {
    const y = 1 - (i / (n - 1)) * 2;
    const r = Math.sqrt(Math.max(0, 1 - y * y));
    const ph = i * ga;
    P[i * 4] = Math.cos(ph) * r;
    P[i * 4 + 1] = y;
    P[i * 4 + 2] = Math.sin(ph) * r;
    P[i * 4 + 3] = azar() * TAU;
  }
  return P;
}

export const Orbe: React.FC<{
  tamano: number;
  puntos?: number;
  radio?: number;
  punto?: number;
  amplitud?: number;
  giro?: number;
}> = ({ tamano, puntos = 1500, radio = 0.34, punto = 1, amplitud = 0.035, giro = 0.14 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const ref = useRef<HTMLCanvasElement>(null);
  const pts = useMemo(() => semillas(puntos), [puntos]);

  useLayoutEffect(() => {
    const ctx = ref.current?.getContext("2d");
    if (!ctx) return;
    const t = frame / fps;
    const ay = 1.1 + t * giro;
    const ax = -0.34;
    const cY = Math.cos(ay);
    const sY = Math.sin(ay);
    const cX = Math.cos(ax);
    const sX = Math.sin(ax);
    const R = tamano * radio;
    const C = tamano / 2;
    ctx.globalCompositeOperation = "source-over";
    ctx.globalAlpha = 1;
    ctx.clearRect(0, 0, tamano, tamano);
    const g = ctx.createRadialGradient(C, C, R * 0.15, C, C, R * 1.45);
    g.addColorStop(0, "rgba(157,130,255,0.09)");
    g.addColorStop(0.55, "rgba(127,230,255,0.026)");
    g.addColorStop(1, "rgba(9,9,12,0)");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, tamano, tamano);
    ctx.globalCompositeOperation = "lighter";
    const ds = punto * Math.max(0.55, Math.min(2.2, tamano / 480));
    const hs = t * 0.04;
    const amp = amplitud * 1.6;
    for (let j = 0; j < pts.length; j += 4) {
      const bx = pts[j];
      const by = pts[j + 1];
      const bz = pts[j + 2];
      const w =
        Math.sin(bx * 3.2 + t * 1.1 + pts[j + 3] * 0.25) *
        Math.sin(by * 2.6 - t * 0.8) *
        Math.cos(bz * 2.2 + t * 0.55);
      const rr = 1 + amp * w;
      const x = bx * rr;
      const y = by * rr;
      const z = bz * rr;
      const x1 = x * cY + z * sY;
      const z1 = z * cY - x * sY;
      const y1 = y * cX - z1 * sX;
      const z2 = y * sX + z1 * cX;
      const ps = 3 / (3 - z2);
      const f = Math.max(-1, Math.min(1, z2 / rr));
      const rim = Math.pow(1 - Math.abs(f), 1.8);
      const front = (f + 1) * 0.5;
      const sz = (0.85 + 1.45 * front + 1.15 * rim) * ds;
      ctx.globalAlpha = Math.min(1, 0.07 + 0.3 * front + 0.8 * rim * 0.75);
      if (rim > 0.3) {
        let h = Math.atan2(y1, x1) / TAU + 0.5 + hs;
        h -= Math.floor(h);
        ctx.fillStyle = ESPECTRO[Math.floor(h * ESPECTRO.length)];
      } else {
        ctx.fillStyle = BONE;
      }
      ctx.fillRect(C + x1 * R * ps - sz / 2, C + y1 * R * ps - sz / 2, sz, sz);
    }
  }, [frame, fps, tamano, radio, punto, amplitud, giro, pts]);

  return <canvas ref={ref} width={tamano} height={tamano} style={{ width: tamano, height: tamano, display: "block" }} />;
};
