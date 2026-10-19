/** Dirección, horarios y mapa; cada bloque aparece solo si tiene datos, y la sección entera si hay alguno. */
export default function Ubicacion({ v }) {
  if (!v.secciones.ubicacion) return null;
  return (
    <section id="ubicacion" className={v.secciones.resenas ? "seccion" : "seccion seccion--alt"}>
      <div className="wrap">
        <div className="seccion-cabecera">
          <span className="eyebrow">Visitanos</span>
          <h2>{v.textos.ubicacion_titulo}</h2>
        </div>
        <div className={`ubicacion${v.mapa ? " ubicacion--mapa" : ""}`}>
          <div className="tarjeta">
            {v.ubicacionTexto ? <p className="direccion">{v.ubicacionTexto}</p> : null}
            {v.mapaLink ? (
              <p>
                <a className="boton boton-chico" href={v.mapaLink} target="_blank" rel="noopener noreferrer">
                  Abrir en Google Maps
                </a>
              </p>
            ) : null}
            {v.secciones.horarios ? (
              <>
                <h3 className="horarios-titulo">Horarios</h3>
                <dl className="horarios">
                  {v.horarios.map((h, i) => (
                    <div key={i}>
                      <dt>{h.dias}</dt>
                      <dd>{h.horas}</dd>
                    </div>
                  ))}
                </dl>
              </>
            ) : null}
          </div>
          {v.mapa ? (
            <iframe
              className="mapa"
              src={v.mapa}
              title={`Mapa: ${v.ubicacionTexto}`}
              loading="lazy"
              referrerPolicy="no-referrer-when-downgrade"
              allowFullScreen
            />
          ) : null}
        </div>
      </div>
    </section>
  );
}
