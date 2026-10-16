import { loadContent } from "../lib/content.mjs";
import { buildView } from "../lib/view.mjs";
import Barra from "./components/Barra.js";
import Footer from "./components/Footer.js";
import Galeria from "./components/Galeria.js";
import Hero from "./components/Hero.js";
import Nosotros from "./components/Nosotros.js";
import Resenas from "./components/Resenas.js";
import Servicios from "./components/Servicios.js";
import Ubicacion from "./components/Ubicacion.js";
import WhatsAppFlotante from "./components/WhatsAppFlotante.js";

export default function Page() {
  const v = buildView(loadContent().data);
  return (
    <>
      <Barra v={v} />
      <Hero v={v} />
      <main>
        <Servicios v={v} />
        <Galeria v={v} />
        <Nosotros v={v} />
        <Resenas v={v} />
        <Ubicacion v={v} />
      </main>
      <Footer v={v} />
      <WhatsAppFlotante v={v} />
    </>
  );
}
