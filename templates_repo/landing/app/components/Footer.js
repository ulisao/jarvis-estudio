import { BotonWhatsApp, T } from "./comunes.js";

export default function Footer({ v }) {
  const anio = new Date().getFullYear();
  return (
    <footer className="pie">
      <div className="wrap">
        <div className="pie-grid">
          <div>
            <p className="pie-nombre">
              <T v={v.nombre} />
            </p>
            <p>
              <T v={v.eslogan} />
            </p>
            <p>
              <T v={v.direccion} />, <T v={v.localidad} />
            </p>
          </div>
          <div>
            <BotonWhatsApp v={v} />
          </div>
        </div>
        <p className="pie-copy">
          © {anio} <T v={v.nombre} />
        </p>
      </div>
    </footer>
  );
}
