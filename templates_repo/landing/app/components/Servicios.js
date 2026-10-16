import { ICONOS } from "../../lib/diseno.mjs";
import { T } from "./comunes.js";

function Icono({ nombre }) {
  return (
    <span className="servicio-icono" aria-hidden="true">
      <svg viewBox="0 0 24 24" focusable="false" dangerouslySetInnerHTML={{ __html: ICONOS[nombre] || ICONOS.check }} />
    </span>
  );
}

function Descripcion({ s }) {
  return (
    <>
      <h3>
        <T v={s.titulo} />
      </h3>
      <p className="servicio-desc">
        <T v={s.descripcion} />
      </p>
    </>
  );
}

function Precio({ s }) {
  return s.precio ? (
    <p className="precio">
      <T v={s.precio} />
    </p>
  ) : null;
}

/** Variantes: tarjetas, lista (filas numeradas) y grilla_iconos. */
export default function Servicios({ v }) {
  const variante = v.diseno.servicios;
  const clase = variante === "grilla_iconos" ? "iconos" : variante;
  return (
    <section id="servicios" className="seccion">
      <div className="wrap">
        <div className="seccion-cabecera">
          <span className="eyebrow">
            <T v={v.rubro} />
          </span>
          <h2>
            <T v={v.textos.servicios_titulo} />
          </h2>
        </div>
        <ul className={`servicios servicios--${clase}`}>
          {v.servicios.map((s, i) =>
            variante === "lista" ? (
              <li key={i}>
                <span className="servicio-num" aria-hidden="true">
                  {String(i + 1).padStart(2, "0")}
                </span>
                <div>
                  <Descripcion s={s} />
                </div>
                <Precio s={s} />
              </li>
            ) : (
              <li key={i} className="tarjeta">
                {variante === "grilla_iconos" ? <Icono nombre={v.iconos[i % v.iconos.length]} /> : null}
                <Descripcion s={s} />
                <Precio s={s} />
              </li>
            ),
          )}
        </ul>
      </div>
    </section>
  );
}
