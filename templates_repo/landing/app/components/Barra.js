import { BotonWhatsApp, T } from "./comunes.js";

/** Barra fija arriba: nombre, anclas y botón de WhatsApp siempre a mano. */
export default function Barra({ v }) {
  return (
    <div className="barra">
      <div className="wrap">
        <a className="barra-nombre" href="#inicio">
          <T v={v.nombre} />
        </a>
        <nav className="barra-links" aria-label="Secciones">
          <a href="#servicios">
            <T v={v.textos.servicios_titulo} />
          </a>
          <a href="#nosotros">Nosotros</a>
          <a href="#ubicacion">Ubicación</a>
        </nav>
        {v.wa ? <BotonWhatsApp v={v} className="boton-chico" /> : null}
      </div>
    </div>
  );
}
