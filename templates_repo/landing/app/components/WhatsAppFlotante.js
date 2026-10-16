import { WhatsAppIcon } from "./comunes.js";

/** Botón fijo abajo a la derecha. Sin número queda gris y con el aviso [COMPLETAR]. */
export default function WhatsAppFlotante({ v }) {
  if (v.wa) {
    return (
      <a
        className="wa-flotante"
        href={v.wa}
        target="_blank"
        rel="noopener noreferrer"
        aria-label={`Escribinos por WhatsApp a ${v.nombre}`}
      >
        <WhatsAppIcon />
        <span>WhatsApp</span>
      </a>
    );
  }
  return (
    <span className="wa-flotante wa-inactivo" title="WhatsApp [COMPLETAR]">
      <WhatsAppIcon />
      <mark className="completar">[COMPLETAR]</mark>
    </span>
  );
}
