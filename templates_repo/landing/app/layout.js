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

export default function RootLayout({ children }) {
  return (
    <html lang="es-AR">
      <body style={view.css}>{children}</body>
    </html>
  );
}
