# Sitio del estudio (Baretta + Ulisao)

Sitio estático, sin build ni dependencias. El chat de Ulisao manda cada consulta por POST al
endpoint de Jarvis (`/api/ulisao/consultas/`).

## Estructura

```
index.html            marcado y copy
css/estilos.css       estilos
js/config.js          modo, endpoint, WhatsApp, Vapi (único lugar para cambiarlos)
js/logica.js          lógica pura (clasificar, payload, validaciones); también la usan los tests
js/ulisao.js          chat, orbe y comportamiento de la página
img/                  foto de Ulises y capturas de las demos
tests/                node --test + payload_ejemplo.json (lo usa QA contra el endpoint)
_headers              cabeceras de seguridad y caché para Cloudflare Pages
```

El chat vive en un `<dialog id="console">`: lo abren el orbe y cualquier elemento con `data-ulisao`.
Los links de WhatsApp llevan `data-wa`: el número sale de `js/config.js` y se conserva el `?text=` de cada uno.

Los scripts son clásicos (`<script src>`), cargados en orden: `config.js`, `logica.js`, `ulisao.js`.

`css/*` y `js/*` se cachean una hora (`_headers`). En `index.html` llevan `?v=<versión>`: **cambiá esa versión en las cuatro referencias cada vez que publiques cambios de CSS o JS**, o los navegadores que ya visitaron la web mezclan el HTML nuevo con el CSS viejo.

## Probar en local

```bash
python -m http.server -d sitio 8080     # http://localhost:8080
```

Desde `localhost` el POST va al endpoint real: hay que sumar `http://localhost:8080` a
`CONSULTAS_ORIGINS` en el `.env` de Jarvis, o poner `modo: 'demo'` en `js/config.js` para no enviar nada.

## Tests

```bash
node --test sitio/tests/
```

## Voz

Está en pausa: con `vapi.publicKey` vacío en `js/config.js` se oculta el micrófono y el copy de voz.
Para activarla: completar `publicKey` y `assistantId`, exponer el SDK como `window.Vapi` y sumar los
orígenes de Vapi al CSP de `_headers` (ver comentario en ese archivo).

## Publicar (Cloudflare Pages)

```bash
npx wrangler pages deploy sitio --project-name ulisao-estudio   # a mano (Node 22+); normalmente lo hace GitHub Actions (.github/workflows/landing.yml) al mergear cambios de sitio/
```

Si cambia el endpoint, actualizar `js/config.js` y `connect-src` en `_headers`.

## Dominio propio

1. En Cloudflare: Workers & Pages → `ulisao-estudio` → Custom domains → agregar el dominio.
   Hacerlo **antes** de crear el CNAME: si el registro DNS existe sin estar asociado, el dominio falla.
2. Subdominio (`www.tudominio.com`): Pages crea el CNAME a `ulisao-estudio.pages.dev` si la zona está en Cloudflare;
   si no, crearlo a mano después del paso 1.
3. Dominio raíz (`tudominio.com`): la zona tiene que estar en Cloudflare (cambiar los nameservers del registrador).
4. Agregar el origen del sitio (`https://tudominio.com`) a `CONSULTAS_ORIGINS` en el `.env` de Jarvis y recrear `web`.
   Sin eso el navegador bloquea el POST por CORS y Ulisao cae al WhatsApp.
   Mismo paso para `https://ulisao-estudio.pages.dev` mientras se use esa URL.
