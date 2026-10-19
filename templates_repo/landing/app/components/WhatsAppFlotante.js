import { WhatsAppIcon } from "./comunes.js";

/** Botón fijo abajo a la derecha. Sin número no se muestra. */
export default function WhatsAppFlotante({ v }) {
  if (!v.wa) return null;
  return (
    <a
      className="wa-flotante"
      href={v.wa}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={v.nombre ? `Escribinos por WhatsApp a ${v.nombre}` : "Escribinos por WhatsApp"}
    >
      <WhatsAppIcon />
      <span>WhatsApp</span>
    </a>
  );
}
