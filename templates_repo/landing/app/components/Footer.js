import { BotonWhatsApp } from "./comunes.js";

export default function Footer({ v }) {
  const anio = new Date().getFullYear();
  return (
    <footer className="pie">
      <div className="wrap">
        {v.nombre ? <p className="pie-nombre">{v.nombre}</p> : null}
        <div className="pie-grid">
          <div>
            {v.eslogan ? <p>{v.eslogan}</p> : null}
            {v.ubicacionTexto ? <p>{v.ubicacionTexto}</p> : null}
          </div>
          {v.wa ? (
            <div>
              <BotonWhatsApp v={v} />
            </div>
          ) : null}
        </div>
        <p className="pie-copy">© {anio}{v.nombre ? ` ${v.nombre}` : ""}</p>
      </div>
    </footer>
  );
}
