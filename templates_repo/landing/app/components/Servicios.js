import { ICONOS } from "../../lib/diseno.mjs";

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
      <h3>{s.titulo}</h3>
      {s.descripcion ? <p className="servicio-desc">{s.descripcion}</p> : null}
    </>
  );
}

function Precio({ s }) {
  return s.precio ? <p className="precio">{s.precio}</p> : null;
}

/** Variantes: tarjetas, lista (filas numeradas) y grilla_iconos. No se muestra sin servicios. */
export default function Servicios({ v }) {
  if (!v.secciones.servicios) return null;
  const variante = v.diseno.servicios;
  const clase = variante === "grilla_iconos" ? "iconos" : variante;
  return (
    <section id="servicios" className="seccion">
      <div className="wrap">
        <div className="seccion-cabecera">
          {v.rubro ? <span className="eyebrow">{v.rubro}</span> : null}
          <h2>{v.textos.servicios_titulo}</h2>
        </div>
        <ul className={`servicios servicios--${clase}`} data-n={v.servicios.length}>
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
