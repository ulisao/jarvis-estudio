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

function Foto({ foto, className }) {
  return (
    <img
      className={className}
      src={foto.src}
      alt={foto.alt}
      width={foto.width}
      height={foto.height}
      loading="lazy"
      decoding="async"
    />
  );
}

const num = (i) => String(i + 1).padStart(2, "0");

/**
 * Variantes: tarjetas, tarjetas_foto (foto arriba), lista (filas numeradas, con miniatura si hay foto),
 * alternado (filas foto + texto que alternan de lado) y grilla_iconos. Un servicio sin foto (pocas fotos)
 * se muestra igual, sin la parte de la imagen. No se muestra sin servicios.
 */
export default function Servicios({ v }) {
  if (!v.secciones.servicios) return null;
  const variante = v.diseno.servicios;
  const clase =
    variante === "grilla_iconos" ? "iconos" : variante === "tarjetas_foto" ? "tarjetas servicios--foto" : variante;
  return (
    <section id="servicios" className="seccion seccion--servicios">
      <div className="wrap">
        <div className="seccion-cabecera">
          {v.rubro ? <span className="eyebrow">{v.rubro}</span> : null}
          <h2>{v.textos.servicios_titulo}</h2>
        </div>
        <ul className={`servicios servicios--${clase}`} data-n={v.servicios.length}>
          {v.servicios.map((s, i) => {
            if (variante === "lista") {
              return (
                <li key={i} className={s.foto ? "con-foto" : undefined}>
                  <span className="servicio-num" aria-hidden="true">
                    {num(i)}
                  </span>
                  <div>
                    <Descripcion s={s} />
                  </div>
                  <Precio s={s} />
                  {s.foto ? <Foto foto={s.foto} className="servicio-thumb" /> : null}
                </li>
              );
            }
            if (variante === "alternado") {
              return (
                <li key={i} className={`fila${s.foto ? "" : " fila--sin-foto"}`}>
                  {s.foto ? (
                    <figure className="fila-foto">
                      <Foto foto={s.foto} />
                    </figure>
                  ) : null}
                  <div className="fila-texto">
                    <span className="fila-num" aria-hidden="true">
                      {num(i)}
                    </span>
                    <Descripcion s={s} />
                    <Precio s={s} />
                  </div>
                </li>
              );
            }
            if (variante === "tarjetas_foto") {
              return (
                <li key={i} className={`tarjeta${s.foto ? " tarjeta--foto" : ""}`}>
                  {s.foto ? <Foto foto={s.foto} className="tarjeta-img" /> : null}
                  <div className="tarjeta-cuerpo">
                    <Descripcion s={s} />
                    <Precio s={s} />
                  </div>
                </li>
              );
            }
            return (
              <li key={i} className="tarjeta">
                {variante === "grilla_iconos" ? <Icono nombre={v.iconos[i % v.iconos.length]} /> : null}
                <Descripcion s={s} />
                <Precio s={s} />
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}
