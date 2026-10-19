/** Fotos de la galería (la disposición depende del tema); no se muestra si no hay ninguna. */
export default function Galeria({ v }) {
  if (!v.secciones.galeria) return null;
  return (
    <section id="galeria" className="seccion seccion--alt">
      <div className="wrap">
        <div className="seccion-cabecera">
          {v.rubro ? <span className="eyebrow">{v.rubro}</span> : null}
          <h2>{v.textos.galeria_titulo}</h2>
        </div>
        <ul className="galeria" data-n={v.galeria.length}>
          {v.galeria.map((g, i) => (
            <li key={i}>
              <img src={g.src} alt={g.alt} width={g.width} height={g.height} loading="lazy" decoding="async" />
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
