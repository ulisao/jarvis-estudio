/** Grilla responsive de fotos; no se muestra si no hay ninguna. */
export default function Galeria({ v }) {
  if (!v.galeria.length) return null;
  return (
    <section id="galeria" className="seccion seccion--alt">
      <div className="wrap">
        <div className="seccion-cabecera">
          <span className="eyebrow">{v.rubro}</span>
          <h2>{v.textos.galeria_titulo}</h2>
        </div>
        <ul className="galeria">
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
