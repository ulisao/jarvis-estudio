import { BotonInstagram, BotonWhatsApp } from "./comunes.js";

/**
 * Banda de cierre: título + los botones que existan (WhatsApp, Instagram, Cómo llegar).
 * Sin ninguno no se muestra. Si la sección Ubicación no existe (sin dirección ni horarios), la localidad va acá.
 */
export default function Cta({ v }) {
  if (!v.secciones.cta) return null;
  const lugar = v.secciones.ubicacion ? "" : v.ubicacionTexto || v.localidad;
  return (
    <section id="contacto" className="cta" aria-labelledby="cta-titulo">
      <div className="wrap">
        <h2 id="cta-titulo">{v.textos.cta_titulo}</h2>
        {lugar ? <p className="cta-lugar">{lugar}</p> : null}
        <div className="cta-botones">
          <BotonWhatsApp v={v} />
          <BotonInstagram v={v} className={v.wa ? "boton-ghost" : ""} />
          {v.mapaLink ? (
            <a className="boton boton-ghost" href={v.mapaLink} target="_blank" rel="noopener noreferrer">
              Cómo llegar
            </a>
          ) : null}
        </div>
      </div>
    </section>
  );
}
