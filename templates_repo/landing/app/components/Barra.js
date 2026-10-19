import { BotonPrincipal } from "./comunes.js";

/** Barra fija arriba: nombre, anclas (solo de secciones que existen) y botón de WhatsApp. */
export default function Barra({ v }) {
  const s = v.secciones;
  return (
    <div className="barra">
      <div className="wrap">
        <a className="barra-nombre" href="#inicio">
          {v.nombre || v.rubro || "Inicio"}
        </a>
        <nav className="barra-links" aria-label="Secciones">
          {s.servicios ? <a href="#servicios">{v.textos.servicios_titulo}</a> : null}
          {s.nosotros ? <a href="#nosotros">Nosotros</a> : null}
          {s.ubicacion ? <a href="#ubicacion">Ubicación</a> : null}
        </nav>
        <BotonPrincipal v={v} className="boton-chico" textoIg="Instagram" />
      </div>
    </div>
  );
}
