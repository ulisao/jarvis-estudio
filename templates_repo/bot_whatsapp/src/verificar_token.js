// Nodo Code "Verificar token" (modo: Run Once for All Items).
// Meta llama con GET ?hub.mode=subscribe&hub.verify_token=...&hub.challenge=... al configurar
// el webhook. Hay que devolver hub.challenge si el token coincide.
//
// CAMBIAR en n8n: poner acá el mismo "Verify token" que se carga en Meta (App > WhatsApp >
// Configuración > Webhook). Inventalo largo y al azar; no lo subas a ningún repo.
const VERIFY_TOKEN = 'CAMBIAR-EN-N8N';

return $input.all().map((item) => {
  const q = (item.json && item.json.query) || {};
  const configurado = VERIFY_TOKEN !== 'CAMBIAR-EN-N8N' && VERIFY_TOKEN.length >= 8;
  const ok =
    configurado &&
    q['hub.mode'] === 'subscribe' &&
    q['hub.verify_token'] === VERIFY_TOKEN &&
    typeof q['hub.challenge'] === 'string';
  return { json: { ok, challenge: ok ? q['hub.challenge'] : '' } };
});
