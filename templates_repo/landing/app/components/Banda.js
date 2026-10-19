import { limpio } from "../../lib/view.mjs";

/**
 * Banda de foto a sangre con texto encima. Lleva la frase si el tema no tiene manifiesto aparte (así no se repite);
 * si no, el nombre del negocio. No se muestra sin foto.
 */
export default function Banda({ v }) {
  const foto = v.fotos.banda;
  if (!foto) return null;
  const conFrase = v.textos.frase && !v.orden.includes("manifiesto");
  const texto = conFrase ? v.textos.frase : limpio(v.nombre);
  const detalle = conFrase ? v.nombre : [v.rubro, v.localidad].filter(Boolean).join(" · ");
  return (
    <section id="banda" className="banda" aria-label={v.nombre ? `${v.nombre}: fotos` : "Fotos"}>
      <img className="banda-img" src={foto.src} alt={foto.alt} width={foto.width} height={foto.height} loading="lazy" decoding="async" />
      {texto ? (
        <div className="wrap banda-cuerpo">
          <p className={`banda-texto${conFrase ? " banda-texto--frase" : ""}`}>{texto}</p>
          {detalle ? <p className="banda-detalle">{detalle}</p> : null}
        </div>
      ) : null}
    </section>
  );
}
