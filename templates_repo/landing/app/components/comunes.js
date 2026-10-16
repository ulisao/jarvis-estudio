import { isCompletar } from "../../lib/view.mjs";

// Muestra el texto; si quedó "[COMPLETAR]" lo resalta para que Ulises lo vea en el preview.
export function T({ v }) {
  return isCompletar(v) ? <mark className="completar">{v}</mark> : v;
}

export function WhatsAppIcon({ size = 28 }) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} aria-hidden="true" focusable="false">
      <path
        fill="currentColor"
        d="M12 2a10 10 0 0 0-8.6 15.1L2 22l5-1.3A10 10 0 1 0 12 2Zm0 18.2c-1.5 0-3-.4-4.3-1.2l-.3-.2-3 .8.8-2.9-.2-.3A8.2 8.2 0 1 1 12 20.2Zm4.5-6.1c-.2-.1-1.5-.7-1.7-.8-.2-.1-.4-.1-.6.1l-.8 1c-.1.2-.3.2-.5.1a6.7 6.7 0 0 1-3.3-2.9c-.3-.4.3-.4.7-1.3.1-.2 0-.3 0-.4l-.8-1.8c-.2-.5-.4-.4-.6-.4h-.5c-.2 0-.4.1-.7.3-.2.3-.9.9-.9 2.2s.9 2.5 1 2.7c.1.2 1.8 2.8 4.4 3.9 1.6.7 2.3.8 3.1.6.5-.1 1.5-.6 1.7-1.2.2-.6.2-1.1.2-1.2-.1-.1-.3-.2-.5-.3Z"
      />
    </svg>
  );
}

/** Botón principal: abre WhatsApp; sin número queda inactivo (y se ve el [COMPLETAR]). */
export function BotonWhatsApp({ v, className = "" }) {
  if (v.wa) {
    return (
      <a className={`boton ${className}`} href={v.wa} target="_blank" rel="noopener noreferrer">
        <T v={v.textos.cta} />
      </a>
    );
  }
  return (
    <p className={`boton boton-inactivo ${className}`}>
      <T v={v.textos.cta} /> (WhatsApp <T v={v.whatsapp} />)
    </p>
  );
}
