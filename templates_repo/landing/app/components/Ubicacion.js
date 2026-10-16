import { T } from "./comunes.js";

/** Tarjeta con dirección y horarios, y el mapa al lado (sin mapa si no hay dirección). */
export default function Ubicacion({ v }) {
  return (
    <section id="ubicacion" className={v.resenas.length ? "seccion" : "seccion seccion--alt"}>
      <div className="wrap">
        <div className="seccion-cabecera">
          <span className="eyebrow">Visitanos</span>
          <h2>
            <T v={v.textos.ubicacion_titulo} />
          </h2>
        </div>
        <div className="ubicacion">
          <div className="tarjeta">
            <p className="direccion">
              <T v={v.direccion} />, <T v={v.localidad} />
            </p>
            {v.mapaLink ? (
              <p>
                <a className="boton boton-chico" href={v.mapaLink} target="_blank" rel="noopener noreferrer">
                  Abrir en Google Maps
                </a>
              </p>
            ) : null}
            <h3 className="horarios-titulo">Horarios</h3>
            <dl className="horarios">
              {v.horarios.map((h, i) => (
                <div key={i}>
                  <dt>
                    <T v={h.dias} />
                  </dt>
                  <dd>
                    <T v={h.horas} />
                  </dd>
                </div>
              ))}
            </dl>
          </div>
          {v.mapa ? (
            <iframe
              className="mapa"
              src={v.mapa}
              title={`Mapa: ${v.direccion}, ${v.localidad}`}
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
