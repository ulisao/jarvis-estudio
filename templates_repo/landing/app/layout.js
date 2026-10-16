import "./globals.css";
import { loadContent } from "../lib/content.mjs";
import { buildView } from "../lib/view.mjs";

const view = buildView(loadContent().data);

export const metadata = {
  title: `${view.nombre} | ${view.rubro}`,
  description: `${view.eslogan}. ${view.direccion}, ${view.localidad}.`,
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

export default function RootLayout({ children }) {
  const { tipografia, estilo } = view.diseno;
  return (
    <html lang="es-AR">
      <head>
        {FUENTES[tipografia].map((f) => (
          <link key={f} rel="preload" href={`/fonts/${f}.woff2`} as="font" type="font/woff2" crossOrigin="anonymous" />
        ))}
      </head>
      <body data-tipo={tipografia} data-estilo={estilo} style={view.css}>
        {children}
      </body>
    </html>
  );
}
