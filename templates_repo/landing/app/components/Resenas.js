import { T } from "./comunes.js";

function Estrellas({ n }) {
  return (
    <div className="estrellas" role="img" aria-label={`${n} de 5 estrellas`}>
      {[1, 2, 3, 4, 5].map((i) => (
        <svg
          key={i}
          viewBox="0 0 24 24"
          aria-hidden="true"
          focusable="false"
          className={i <= n ? "" : "estrella-vacia"}
        >
          <path fill="currentColor" d="m12 2.5 2.9 6 6.6.9-4.8 4.6 1.2 6.5L12 17.4l-5.9 3.1 1.2-6.5-4.8-4.6 6.6-.9z" />
        </svg>
      ))}
    </div>
  );
}

/** Reseñas reales como tarjetas con estrellas; no se muestra si no hay. */
export default function Resenas({ v }) {
  if (!v.resenas.length) return null;
  return (
    <section id="resenas" className="seccion seccion--alt">
      <div className="wrap">
        <div className="seccion-cabecera">
          <span className="eyebrow">Opiniones</span>
          <h2>
            <T v={v.textos.resenas_titulo} />
          </h2>
        </div>
        <ul className="resenas">
          {v.resenas.map((r, i) => (
            <li key={i}>
              <figure className="tarjeta resena">
                <Estrellas n={r.estrellas} />
                <blockquote>{r.texto}</blockquote>
                <figcaption>{r.autor}</figcaption>
              </figure>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
