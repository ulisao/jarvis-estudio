const CON_FOTO = ["calido", "profesional"];

export default function Nosotros({ v }) {
  if (!v.secciones.nosotros) return null;
  const foto = CON_FOTO.includes(v.diseno.tema) ? v.galeria[1] || v.galeria[0] : null;
  return (
    <section id="nosotros" className="seccion">
      <div className={`wrap nosotros${foto ? " nosotros--foto" : ""}`}>
        <div className="seccion-cabecera">
          {v.nombre ? <span className="eyebrow">{v.nombre}</span> : null}
          <h2>{v.textos.sobre_nosotros_titulo}</h2>
        </div>
        <div className="nosotros-texto">
          {v.textos.parrafos.map((p, i) => (
            <p key={i}>{p}</p>
          ))}
        </div>
        {foto ? (
          <figure className="nosotros-foto">
            <img src={foto.src} alt={foto.alt} width={foto.width} height={foto.height} loading="lazy" decoding="async" />
          </figure>
        ) : null}
      </div>
    </section>
  );
}
