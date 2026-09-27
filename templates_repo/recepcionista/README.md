# Plantilla recepcionista IA (3.F3)

Asistente de **voz** para la web de un comercio, sobre **Vapi**, derivado del asistente del
estudio (2.V1, `apps/voice/assistant.json`) y parametrizado por `content.json`. Contesta
horarios, dirección, servicios y precios cargados, preguntas frecuentes y franjas de
turnos, y cuando hace falta una persona **le pasa a quien llama el contacto del dueño**.

> **Corre en la cuenta de Vapi del cliente**, con *su* clave y *su* facturación. Jarvis no
> interviene: el asistente generado no tiene webhooks ni tools que apunten a Jarvis (ni a
> ningún otro servidor). Jarvis nunca llama a nadie.

## Qué hace

- Primera frase fija (no se puede sacar): *"Hola, soy el asistente automático de
  &lt;nombre&gt;. Esta conversación puede quedar grabada. ¿En qué te puedo ayudar?"*.
  `saludo` solo reemplaza el cierre "¿En qué te puedo ayudar?".
- Mismos límites que el del estudio: 5 minutos (`maxDurationSeconds: 300`), corta a los
  20 s de silencio (pregunta "¿Seguís ahí?" a los 10 s), `claude-haiku-4-5`, transcripción
  en español (Deepgram `nova-2`), voz `azure` `es-AR-ElenaNeural` salvo que `voz` diga otra.
- **No inventa**: el prompt solo tiene lo cargado en `content.json`. Precios, solo los de
  `servicios[].precio`; lo que no está lo "confirma el comercio". FAQs con respuesta
  `[COMPLETAR]` no se contestan: se deriva.
- **Sin tools** (solo `endCall`, nativa de Vapi, para cortar amablemente). No reserva turnos
  ni avisa a nadie: informa las franjas, toma el pedido en la charla y le pasa a la persona
  el WhatsApp/teléfono/email de `derivar_a` para que el comercio lo confirme. El dueño ve
  además cada llamada (grabación, transcripción, resumen) en el dashboard de Vapi
  (*Call Logs*).

## Generar el asistente

```bash
npm ci
cp /ruta/al/content.json .          # o: CONTENT_PATH=/ruta/content.json npm run render
npm run render                      # valida contra schema.json y escribe dist/assistant.json
npm run render -- --estricto        # igual, pero falla si queda algún "[COMPLETAR]" (para entregar)
npm test                            # tests (node --test)
```

Contenido: `CONTENT_PATH` > `content.json` de esta carpeta (en `.gitignore`) >
`content.example.json` (comercio ficticio, con AVISO). `OUT_PATH` cambia la salida.

Archivos: `assistant.template.json` (config de Vapi con `${...}`), `prompt.template.md`
(system prompt con `${...}`), `lib/render.mjs` (validación + armado), `schema.json`.
Para cambiar textos, editar `content.json` y volver a generar; no editar a mano
`dist/assistant.json`.

## Formato de `content.json`

El formato base de `../README.md` (con `servicios` 1–20) más:

| Campo | Tipo | Notas |
| --- | --- | --- |
| `faqs` | lista de `{pregunta, respuesta, palabras_clave?}` | Igual que el bot. Obligatorio (puede ser `[]`), máx. 30. `palabras_clave` se acepta pero no se usa. |
| `derivar_a` | `{nombre?, whatsapp?, telefono?, email?}` | Contacto del dueño que se le pasa a quien llama. Al menos uno de los tres; admiten `[COMPLETAR]`. Si ninguno es real, usa el `whatsapp` del comercio. |
| `agenda` | `{toma_turnos: false}` o `{toma_turnos: true, franjas: [{dias, horas}], duracion_minutos?, indicaciones?}` | Franjas 1–14; duración 5–480 min. |
| `saludo` | texto, opcional | Máx. 200. Reemplaza "¿En qué te puedo ayudar?". No admite `[COMPLETAR]` (si no se sabe, omitir). |
| `voz` | `{proveedor, id}`, opcional | `proveedor`: azure, 11labs, openai, playht, cartesia, vapi. Sin `[COMPLETAR]`. |

`servicios[].precio` **no** admite `[COMPLETAR]` acá: un precio es real o no está.
Con `[COMPLETAR]` en otros campos el render anda (el prompt dice "no está cargado" y nunca
lee "[COMPLETAR]" en voz alta) pero los lista; `--estricto` falla.

## Crear la cuenta de Vapi del cliente

Todo con los datos **del cliente** (no los del estudio):

1. Crear la cuenta en <https://dashboard.vapi.ai> con el email del comercio y cargar un
   medio de pago (Vapi cobra por minuto; revisar precios vigentes y poner un límite de
   gasto si el dashboard lo permite).
2. En *API Keys* (u *Organization → API Keys*) quedan dos claves:
   - **Private key**: solo para subir/editar el asistente. No se comparte, no va en la web
     ni en este repo. Si se usa desde la compu de Ulises, se borra del historial al terminar.
   - **Public key**: la del widget. Restringirla a los dominios de la web del cliente
     (*allowed origins*) si el dashboard lo ofrece.

## Subir el asistente

Opción A — API (`POST /assistant`), con la **private key del cliente** en una variable de
entorno (nunca escrita en archivos):

```bash
read -rs VAPI_PRIVATE_KEY && export VAPI_PRIVATE_KEY   # pegarla, no queda en el historial
curl -sS -X POST https://api.vapi.ai/assistant \
  -H "Authorization: Bearer $VAPI_PRIVATE_KEY" \
  -H "Content-Type: application/json" \
  --data @dist/assistant.json
unset VAPI_PRIVATE_KEY
```

La respuesta trae el `id` del asistente (anotarlo). Para actualizarlo después de cambiar
`content.json`: `PATCH https://api.vapi.ai/assistant/<id>` con el mismo body.

Opción B — dashboard: *Assistants → Create Assistant → Blank*, y cargar a mano los campos
de `dist/assistant.json` (first message, system prompt, modelo, voz, transcriber, duración
máxima 300 s, silencio 20 s, grabación). Más lento y fácil de errar: preferir la A.

Después: probarlo con *Talk to Assistant* en el dashboard (horarios, un precio cargado, uno
no cargado, un turno, "quiero hablar con alguien").

Nombres de campos del esquema de Vapi: los mismos que usa 2.V1 (ver `docs/decisiones.md`,
`[2.V1]`). Si Vapi rechaza el modelo `claude-haiku-4-5`, poner el id con fecha que acepte
en `assistant.template.json`.

## Embeber el widget en la web del cliente

Con la **public key** y el `id` del asistente (ambos pueden ir en el HTML; la private key
nunca). Antes de `</body>`:

```html
<script>
  (function (d, t) {
    var g = d.createElement(t), s = d.getElementsByTagName(t)[0];
    g.src = "https://cdn.jsdelivr.net/gh/VapiAI/html-script-tag@latest/dist/assets/index.js";
    g.defer = true;
    g.async = true;
    s.parentNode.insertBefore(g, s);
    g.onload = function () {
      window.vapiSDK.run({
        apiKey: "PUBLIC_KEY_DEL_CLIENTE",
        assistant: "ID_DEL_ASISTENTE",
        config: {}
      });
    };
  })(document, "script");
</script>
```

Aparece un botón flotante para hablar desde el navegador. Si la web es la landing de la
Fábrica (3.F1), va en `app/layout.js` como `<Script>` de `next/script`. Verificar el
snippet vigente en la documentación de Vapi (*Web SDK / HTML script tag*) antes de
entregar; conviene fijar una versión en lugar de `@latest`. Cuidar que no tape el botón
de WhatsApp de la landing (`config` acepta posición).

## Nota legal

- **Se presenta como asistente automático** en la primera frase y lo repite si le
  preguntan. No se hace pasar por una persona.
- **Avisa que la conversación puede quedar grabada** antes de cualquier otra cosa
  (`artifactPlan.recordingEnabled: true`). Si el cliente no quiere grabar, poner `false`
  en `assistant.template.json` y sacar la frase de aviso de `lib/render.mjs` (las dos
  cosas juntas). Las grabaciones quedan en la cuenta de Vapi del cliente: es su
  responsabilidad como titular de esos datos (Ley 25.326 de Protección de Datos
  Personales); conviene mencionarlo en la política de privacidad de su web.
- **Sin llamadas salientes**: la plantilla no tiene número de teléfono ni campañas; solo
  atiende a quien entra desde la web. No usarla para llamar a terceros.
- No pide datos sensibles (DNI, tarjetas, contraseñas) y no promete precios, plazos ni
  turnos: los confirma el comercio.
