import { InstagramIcon } from "./comunes.js";

/** Pie con columnas (contacto, horarios, redes); cada una aparece solo si tiene datos. */
export default function Footer({ v }) {
  const anio = new Date().getFullYear();
  const contacto = v.wa || v.ubicacionTexto || v.localidad || v.mapaLink;
  return (
    <footer className="pie">
      <div className="wrap">
        {v.nombre ? <p className="pie-nombre">{v.nombre}</p> : null}
        <div className="pie-grid">
          <div className="pie-col pie-col--marca">
            {v.eslogan ? <p>{v.eslogan}</p> : null}
            {v.rubro ? <p className="pie-rubro">{v.rubro}</p> : null}
          </div>
          {contacto ? (
            <div className="pie-col">
              <h2 className="pie-titulo">Contacto</h2>
              {v.ubicacionTexto || v.localidad ? <p>{v.ubicacionTexto || v.localidad}</p> : null}
              {v.wa ? (
                <p>
                  <a href={v.wa} target="_blank" rel="noopener noreferrer">
                    WhatsApp
                  </a>
                </p>
              ) : null}
              {v.mapaLink ? (
                <p>
                  <a href={v.mapaLink} target="_blank" rel="noopener noreferrer">
                    Cómo llegar
                  </a>
                </p>
              ) : null}
            </div>
          ) : null}
          {v.secciones.horarios ? (
            <div className="pie-col">
              <h2 className="pie-titulo">Horarios</h2>
              <dl className="pie-horarios">
                {v.horarios.map((h, i) => (
                  <div key={i}>
                    <dt>{h.dias}</dt>
                    <dd>{h.horas}</dd>
                  </div>
                ))}
              </dl>
            </div>
          ) : null}
          {v.igUrl ? (
            <div className="pie-col">
              <h2 className="pie-titulo">Redes</h2>
              <p>
                <a className="pie-ig" href={v.igUrl} target="_blank" rel="noopener noreferrer">
                  <InstagramIcon size={18} />@{v.instagram}
                </a>
              </p>
            </div>
          ) : null}
        </div>
        <p className="pie-copy">
          © {anio}
          {v.nombre ? ` ${v.nombre}` : ""}
        </p>
      </div>
    </footer>
  );
}
