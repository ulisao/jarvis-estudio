import { loadContent } from "../lib/content.mjs";
import { buildView } from "../lib/view.mjs";
import Banda from "./components/Banda.js";
import Barra from "./components/Barra.js";
import Cta from "./components/Cta.js";
import Footer from "./components/Footer.js";
import Galeria from "./components/Galeria.js";
import Hero from "./components/Hero.js";
import Manifiesto from "./components/Manifiesto.js";
import Nosotros from "./components/Nosotros.js";
import Resenas from "./components/Resenas.js";
import Servicios from "./components/Servicios.js";
import Ubicacion from "./components/Ubicacion.js";
import WhatsAppFlotante from "./components/WhatsAppFlotante.js";

// Secciones ordenables: el orden de cada tema sale de lib/composicion.mjs (v.orden, solo las que existen).
const SECCIONES = {
  manifiesto: Manifiesto,
  servicios: Servicios,
  banda: Banda,
  galeria: Galeria,
  nosotros: Nosotros,
  resenas: Resenas,
  ubicacion: Ubicacion,
  cta: Cta,
};

export default function Page() {
  const v = buildView(loadContent().data);
  return (
    <>
      <Barra v={v} />
      <Hero v={v} />
      <main>
        {v.orden.map((id) => {
          const Seccion = SECCIONES[id];
          return <Seccion key={id} v={v} />;
        })}
      </main>
      <Footer v={v} />
      <WhatsAppFlotante v={v} />
    </>
  );
}
