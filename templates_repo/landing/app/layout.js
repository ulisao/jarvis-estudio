import "./globals.css";
import { loadContent } from "../lib/content.mjs";
import { buildView, tituloMeta } from "../lib/view.mjs";

const view = buildView(loadContent().data);
const meta = tituloMeta(view);

export const metadata = {
  title: meta.title,
  description: meta.description,
};

export const viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: view.css["--primario"],
};

// Fuentes que usa cada par tipográfico (las del título y del cuerpo se precargan: evita el salto al cargar).
const FUENTES = {
  moderna: ["outfit", "inter"],
  clasica: ["playfair-display", "source-sans-3"],
  calida: ["dm-serif-display", "dm-sans"],
  industrial: ["barlow-condensed-700", "barlow-400", "barlow-600"],
};
const FUENTES_TEMA = {
  oscuro: ["anton", "barlow-400", "barlow-600"],
  editorial: ["cormorant-garamond", "inter"],
  calido: FUENTES.calida,
  color: ["bricolage-grotesque", "dm-sans"],
  profesional: FUENTES.moderna,
  tipografico: ["archivo-black", "inter"],
};

export default function RootLayout({ children }) {
  const { tipografia, estilo, tema } = view.diseno;
  const fuentes = tipografia ? FUENTES[tipografia] : FUENTES_TEMA[tema];
  return (
    <html lang="es-AR">
      <head>
        {fuentes.map((f) => (
          <link key={f} rel="preload" href={`/fonts/${f}.woff2`} as="font" type="font/woff2" crossOrigin="anonymous" />
        ))}
      </head>
      <body data-tema={tema} data-tipo={tipografia || undefined} data-estilo={estilo || undefined} style={view.css}>
        {children}
      </body>
    </html>
  );
}
