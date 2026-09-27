# Widget de voz (2.V4)

Botón flotante "Hablar con el asistente" para la web del estudio. JS + CSS sin build ni
framework. Usa el Vapi Web SDK (`@vapi-ai/web@2.3.8`, desde jsDelivr) con la clave
pública; la clave y el assistant id vienen de `GET /voice/status`, no del código.

## Cómo embeberlo

Jarvis sirve los archivos en `/voice/widget/` (`jarvis-voice.js`, `jarvis-voice.css`,
`demo.html`). En la web del estudio, antes de `</body>`:

```html
<script src="https://jarvis.<dominio>/voice/widget/jarvis-voice.js"
        data-status-url="https://jarvis.<dominio>/voice/status" defer></script>
```

Atributos opcionales:

| Atributo | Para qué |
| --- | --- |
| `data-whatsapp-url` | link `https://wa.me/...` de respaldo si `/voice/status` no responde |
| `data-css` | otra URL para el CSS, o `false` para no inyectarlo (por defecto `jarvis-voice.css` al lado del `.js`) |
| `data-sdk-url` | otra URL ESM del Vapi Web SDK (por defecto la versión fija) |

También se pueden copiar `jarvis-voice.js` y `jarvis-voice.css` al hosting del estudio
(juntos en la misma carpeta); `data-status-url` sigue apuntando a Jarvis.

## Qué hace

1. `fetch(data-status-url, {cache: "no-store"})`.
2. `enabled: true` → botón "Hablar con el asistente" + aviso "Asistente automático · la
   conversación puede quedar grabada". Presupuesto cortado o sin configurar → link
   "Escribinos por WhatsApp" (`whatsapp_url`). Sin `whatsapp_url` → nada. Si el fetch
   falla → nada (o el `data-whatsapp-url` de respaldo); nunca el botón de voz.
3. Recién al tocar el botón carga el SDK (`import()` dinámico), `new Vapi(public_key)` y
   `vapi.start(assistant_id)`: ahí el navegador pide el micrófono.
4. Estados: conectando → en llamada (botón "Cortar") → terminado ("Volver a llamar");
   error → "Reintentar" + link a WhatsApp si hay. Los estados se anuncian con `aria-live`.

Todo el CSS está bajo `.jv-*` (sin estilos globales), mobile first, respeta
`safe-area-inset-*` y `prefers-reduced-motion`, botón de 52 px, contraste AA.

## Configuración en Jarvis (`.env`)

```
VOICE_WIDGET_ORIGINS=https://www.<estudio>.com,https://<estudio>.com
VOICE_WHATSAPP_URL=https://wa.me/549XXXXXXXXXX
```

`VOICE_WIDGET_ORIGINS` es el **origen** de la web del estudio (esquema + dominio, sin
path ni `/` final), el que hace el `fetch` a `/voice/status`. Si la web responde con y
sin `www`, poner los dos. La demo servida por Jarvis es del mismo origen y no lo necesita.

## Probar desde el celular

El micrófono solo funciona en **https** (o `localhost`).

1. Abrir `https://jarvis.<dominio>/voice/widget/demo.html` en el celular con datos
   móviles. Para probar contra otro Jarvis: `demo.html?status=https://.../voice/status`
   (y opcional `&wa=https://wa.me/...`).
2. Tocar "Hablar con el asistente", aceptar el micrófono, hablar, pedir un callback o
   "que me llamen ahora", y cortar.
3. Revisar el dashboard de Vapi (Call Logs), Telegram (aviso urgente y resumen de la
   llamada) y el `Call` en el admin.

## Tests

```bash
npm --prefix web_widget test
```

`node --test`, sin dependencias: `jarvis-voice.js` exporta sus funciones en Node
(`decideView`, `nextState`, `createCall`, `init`, ...) y los tests usan un DOM mínimo
(`test/fake-dom.js`), un `fetch` falso y un Vapi falso. Sin red.
