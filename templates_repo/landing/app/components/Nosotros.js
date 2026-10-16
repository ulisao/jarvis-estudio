import { T } from "./comunes.js";

export default function Nosotros({ v }) {
  return (
    <section id="nosotros" className="seccion">
      <div className="wrap nosotros">
        <div className="seccion-cabecera">
          <span className="eyebrow">
            <T v={v.nombre} />
          </span>
          <h2>
            <T v={v.textos.sobre_nosotros_titulo} />
          </h2>
        </div>
        <div className="nosotros-texto">
          {v.textos.parrafos.map((p, i) => (
            <p key={i}>
              <T v={p} />
            </p>
          ))}
        </div>
      </div>
    </section>
  );
}
