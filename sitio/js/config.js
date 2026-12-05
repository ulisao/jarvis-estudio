/* Configuración de Ulisao. Es el único lugar para cambiar estos valores.
   modo 'demo': Ulisao conversa en el navegador y no envía nada (vista previa).
   modo 'vivo': cada consulta se manda por POST a `endpoint`.
     POST JSON -> { nombre, negocio, necesidad, detalle, contacto, horario, canal, pagina, creado }
     Cualquier 2xx cuenta como recibido; 429 y otros errores caen al WhatsApp.
   Voz (Vapi Web SDK), hoy en pausa: con `vapi.publicKey` vacío se oculta el micrófono
     y el copy que habla de voz. Para activarla, exponé el SDK como window.Vapi
     (import Vapi from '@vapi-ai/web'; window.Vapi = Vapi), completá publicKey y assistantId
     y sumá los orígenes de Vapi al CSP de `_headers`. */
window.ULISAO_CONFIG = {
  modo: 'vivo',
  // El dominio va a cambiar cuando Ulises compre uno propio: actualizar acá, en el CSP
  // (connect-src de `_headers`) y en CONSULTAS_ORIGINS del .env de Jarvis.
  endpoint: 'https://jarvis.friese.com.ar/api/ulisao/consultas/',
  vapi: { publicKey: '', assistantId: '' },
  whatsapp: '5493472430136',
  whatsappVisible: '3472 43-0136',
};
