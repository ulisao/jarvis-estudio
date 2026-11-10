import { loadFont } from "@remotion/fonts";
import React from "react";
import { AbsoluteFill, cancelRender, continueRender, delayRender, staticFile } from "remotion";

// Design tokens of the live site (sitio/css/estilos.css).
export const WEB = {
  ink: "#09090c",
  ink2: "#0e0e13",
  ink3: "#16161d",
  line: "#23232b",
  line2: "#35353f",
  bone: "#eeebe5",
  ash: "#a4a1ab",
  smoke: "#696772",
  live: "#86e3a9",
  sans: '"Instrument Sans", system-ui, sans-serif',
  serif: '"Instrument Serif", Georgia, serif',
  mono: '"IBM Plex Mono", ui-monospace, monospace',
  spec: "conic-gradient(from 210deg,#7fe6ff,#9d82ff,#ff8cc6,#ffbd7f,#7fe6ff)",
} as const;

const fuentes = delayRender("Cargando las fuentes de la web");
Promise.all([
  ...[400, 500, 600].map((w) =>
    loadFont({
      family: "Instrument Sans",
      url: staticFile(`fonts/instrument-sans-latin-${w}-normal.woff2`),
      weight: String(w),
    }),
  ),
  loadFont({
    family: "Instrument Serif",
    url: staticFile("fonts/instrument-serif-latin-400-italic.woff2"),
    weight: "400",
    style: "italic",
  }),
  ...[400, 500].map((w) =>
    loadFont({
      family: "IBM Plex Mono",
      url: staticFile(`fonts/ibm-plex-mono-latin-${w}-normal.woff2`),
      weight: String(w),
    }),
  ),
])
  .then(() => continueRender(fuentes))
  .catch((e) => cancelRender(e));

const GRANO =
  "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='180' height='180'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='2' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E\")";

/** Page background: ink, the Ulisao section glow and the film grain. */
export const FondoWeb: React.FC = () => (
  <AbsoluteFill
    style={{
      background:
        "radial-gradient(70% 42% at 72% 34%,rgba(157,130,255,.13),transparent 70%),radial-gradient(60% 36% at 26% 78%,rgba(127,230,255,.07),transparent 70%)," +
        WEB.ink,
    }}
  >
    <AbsoluteFill style={{ opacity: 0.035, backgroundImage: GRANO }} />
  </AbsoluteFill>
);

/** `.glyph`: the spectrum ring of the site's logo. */
export const Glifo: React.FC<{ tamano: number }> = ({ tamano }) => (
  <span
    style={{
      flex: "none",
      display: "inline-block",
      width: tamano,
      height: tamano,
      borderRadius: "50%",
      background: `radial-gradient(circle,${WEB.ink} 0 43%,transparent 45%),${WEB.spec}`,
      boxShadow: `0 0 ${tamano * 0.9}px rgba(157,130,255,.35)`,
    }}
  />
);

export const Marca: React.FC<{ tamano?: number }> = ({ tamano = 44 }) => (
  <div
    style={{
      display: "inline-flex",
      alignItems: "center",
      gap: tamano * 0.5,
      fontFamily: WEB.sans,
      fontWeight: 600,
      fontSize: tamano,
      letterSpacing: "-.02em",
      color: WEB.bone,
    }}
  >
    <Glifo tamano={tamano * 0.95} />
    Baretta
  </div>
);

/** `.label`: uppercase mono text between square brackets. */
export const Etiqueta: React.FC<{ children: React.ReactNode; tamano?: number }> = ({
  children,
  tamano = 28,
}) => (
  <p
    style={{
      margin: 0,
      fontFamily: WEB.mono,
      fontWeight: 500,
      fontSize: tamano,
      lineHeight: 1.4,
      letterSpacing: ".08em",
      textTransform: "uppercase",
      color: WEB.ash,
    }}
  >
    <span style={{ color: WEB.smoke }}>[&nbsp;</span>
    {children}
    <span style={{ color: WEB.smoke }}>&nbsp;]</span>
  </p>
);

/** `em.s`: the italic serif accent of the site's headings. */
export const Acento: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <em
    style={{
      fontFamily: WEB.serif,
      fontStyle: "italic",
      fontWeight: 400,
      letterSpacing: "-.005em",
      fontSize: "1.08em",
    }}
  >
    {children}
  </em>
);

export const Pildora: React.FC<{ color: string; children: React.ReactNode; tamano?: number }> = ({
  color,
  children,
  tamano = 25,
}) => (
  <span
    style={{
      display: "inline-flex",
      alignItems: "center",
      gap: tamano * 0.75,
      padding: `${tamano * 0.6}px ${tamano}px`,
      border: `2px solid ${WEB.line2}`,
      borderRadius: 999,
      background: "rgba(9,9,12,.6)",
      fontFamily: WEB.mono,
      fontWeight: 500,
      fontSize: tamano,
      lineHeight: 1,
      letterSpacing: ".08em",
      textTransform: "uppercase",
      color: WEB.ash,
      whiteSpace: "nowrap",
    }}
  >
    <i
      style={{
        width: tamano * 0.56,
        height: tamano * 0.56,
        borderRadius: "50%",
        background: color,
        boxShadow: `0 0 ${tamano}px ${color}`,
      }}
    />
    {children}
  </span>
);
