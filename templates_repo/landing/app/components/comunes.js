import { limpio } from "../../lib/view.mjs";

// Modo limpio: muestra el texto; si falta o quedó "[COMPLETAR]" no muestra nada (nunca una marca visible).
export function T({ v }) {
  return limpio(v) || null;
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

/** Botón de WhatsApp; sin número no hay botón. */
export function BotonWhatsApp({ v, className = "" }) {
  if (!v.wa) return null;
  return (
    <a className={`boton ${className}`} href={v.wa} target="_blank" rel="noopener noreferrer">
      {v.textos.cta}
    </a>
  );
}

export function InstagramIcon({ size = 20 }) {
  return (
    <svg
      viewBox="0 0 24 24"
      width={size}
      height={size}
      aria-hidden="true"
      focusable="false"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <rect x="3" y="3" width="18" height="18" rx="5" />
      <circle cx="12" cy="12" r="4" />
      <circle cx="17.3" cy="6.7" r="0.6" fill="currentColor" />
    </svg>
  );
}

/** Botón "Seguinos en Instagram"; sin usuario no hay botón. */
export function BotonInstagram({ v, className = "", texto = "Seguinos en Instagram" }) {
  if (!v.igUrl) return null;
  return (
    <a className={`boton boton-ig ${className}`} href={v.igUrl} target="_blank" rel="noopener noreferrer">
      <InstagramIcon />
      {texto}
    </a>
  );
}

/** Botón principal: WhatsApp si hay número; si no, Instagram. Sin ninguno de los dos, no hay botón. */
export function BotonPrincipal({ v, className = "", textoIg }) {
  if (v.wa) return <BotonWhatsApp v={v} className={className} />;
  return <BotonInstagram v={v} className={className} texto={textoIg} />;
}
