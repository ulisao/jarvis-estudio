/** Frase grande con la voz de la marca (`textos.frase`); no se muestra sin frase. */
export default function Manifiesto({ v }) {
  if (!v.secciones.manifiesto) return null;
  return (
    <section id="manifiesto" className="manifiesto" aria-label="Manifiesto">
      <div className="wrap">
        <p className="manifiesto-frase">{v.textos.frase}</p>
        {v.nombre ? <p className="manifiesto-firma">{v.nombre}</p> : null}
      </div>
    </section>
  );
}
