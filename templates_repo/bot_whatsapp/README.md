# Plantilla bot de WhatsApp (3.F2)

Flujo de **n8n** que contesta preguntas frecuentes por WhatsApp: horarios, dirección,
precios cargados, FAQs propias del comercio y "hablar con una persona".

> **Solo con la API oficial de WhatsApp Business (Cloud API de Meta) del cliente.**
> Nunca un WhatsApp personal ni librerías no oficiales (whatsapp-web.js, Baileys, etc.):
> violan los términos de WhatsApp y hacen que bloqueen el número.
>
> **Jarvis nunca manda mensajes a leads.** Esta plantilla se le entrega al cliente: corre
> en *su* n8n, con *su* app de Meta y *su* número, y la opera el cliente. El bot solo
> contesta a quien le escribe primero.

## Qué hace

```
Meta (GET)  -> Webhook verificación -> Verificar token -> 200 challenge | 403
Meta (POST) -> Webhook mensajes -> Armar respuesta -> Enviar respuesta (Graph API /{phone_number_id}/messages)
                                                  \-> ¿Derivar a humano? -> Avisar al dueño (email)
```

- Reconoce la intención por palabras clave (sin tildes ni mayúsculas): horarios, dirección,
  precios, FAQs de `content.json` y pedido de una persona. También el menú numérico (1–4).
  Si no entiende, contesta el menú.
- **Precios**: solo los que están cargados en `servicios[].precio`. Si no hay ninguno,
  dice que se pasan por consulta. Nunca inventa.
- **Derivar a humano**: le contesta al cliente que lo van a contactar, le manda un email al
  dueño (`derivar_a.email`) con el nombre, número y mensaje, y el bot deja de contestarle a
  ese número por `derivar_a.pausa_horas` (12 por defecto) para no pisar a la persona.
  Una FAQ con respuesta `[COMPLETAR]` también deriva (nunca se manda `[COMPLETAR]`).
- Ignora estados de entrega (`statuses`) y mensajes repetidos (Meta reintenta).
- El `phone_number_id` sale del propio webhook: no hay que configurarlo.
- Sin claves en el JSON: el token de Meta y el SMTP son credenciales de n8n.

## Generar el flujo

```bash
npm ci
cp /ruta/al/content.json .       # o: CONTENT_PATH=/ruta/content.json npm run render
npm run render                   # valida contra schema.json y escribe dist/flow.json
npm run render -- --estricto     # igual, pero falla si queda algún "[COMPLETAR]" (para entregar)
npm test                         # tests (node --test)
```

Contenido: `CONTENT_PATH` > `content.json` de esta carpeta (en `.gitignore`) >
`content.example.json` (comercio ficticio, con AVISO). Otras variables: `OUT_PATH`
(salida) y `GRAPH_VERSION` (por defecto `v23.0`; usar la vigente de Meta).

Formato de `content.json`: el formato base de `../README.md` más:

| Campo | Tipo | Notas |
| --- | --- | --- |
| `faqs` | lista de `{pregunta, respuesta, palabras_clave?}` | Máx. 30. Sin `palabras_clave` usa las palabras de 4+ letras de la pregunta. |
| `derivar_a` | `{email, pausa_horas?}` | Email del dueño o `[COMPLETAR]`; pausa 0–168 h (12 por defecto). |
| `mensajes` | `{bienvenida?, no_entendi?, derivacion?}` | Opcional; si falta, textos por defecto. |

`servicios` acepta 1–20 (la landing pide 3–6). Para cambiar textos, editar `content.json`
y volver a generar: no editar a mano el nodo *Armar respuesta*.

## Importar en n8n

En el n8n del cliente: **Workflows → Import from File** y elegir `dist/flow.json`
(o por CLI: `n8n import:workflow --input=flow.json`). El flujo queda **inactivo**.

Prueba local en un n8n limpio (sin puertos publicados, se borra al final):

```bash
docker compose -f templates_repo/bot_whatsapp/n8n-test.compose.yml run --rm n8n import:workflow --input=/data/flow.json
docker compose -f templates_repo/bot_whatsapp/n8n-test.compose.yml run --rm n8n list:workflow
docker compose -f templates_repo/bot_whatsapp/n8n-test.compose.yml down -v
```

## Conectarlo a la WhatsApp Cloud API del cliente

Todo esto se hace con las cuentas **del cliente** (no las del estudio).

1. **App de Meta**: en <https://developers.facebook.com/apps> crear una app tipo *Business*
   asociada al portfolio comercial del cliente y agregarle el producto **WhatsApp**.
   Registrar el número del comercio (WhatsApp → *API Setup*). Anotar el
   *Phone number ID* para verificar que coincide con el del webhook.
2. **Token permanente**: en *Configuración del negocio → Usuarios del sistema* crear un
   usuario del sistema (admin), asignarle la app y el número/WABA, y generar un token con los
   permisos `whatsapp_business_messaging` y `whatsapp_business_management`, sin vencimiento.
   El token temporal de *API Setup* vence en 24 h: no sirve para producción.
3. **Credencial en n8n**: *Credentials → New → Header Auth*.
   Name: `Authorization` · Value: `Bearer <token del usuario del sistema>`.
   Nombre sugerido: "WhatsApp Cloud API (<comercio>)". Elegirla en el nodo
   **Enviar respuesta (Graph API)**.
4. **Verify token**: inventar un texto largo al azar y ponerlo en el nodo **Verificar token**
   (reemplazar `CAMBIAR-EN-N8N`). Mientras siga el valor por defecto, la verificación se rechaza.
5. **Email al dueño**: crear una credencial **SMTP** en n8n (la del mail del comercio) y
   elegirla en **Avisar al dueño (email)**. Revisar el remitente (`fromEmail`): muchos
   servidores exigen que sea la misma cuenta del SMTP.
6. **Activar** el flujo (la URL de producción del webhook solo responde con el flujo activo).
   n8n tiene que ser accesible por **HTTPS** público con certificado válido (Meta lo exige).
7. **Webhook en Meta**: App → WhatsApp → *Configuración* → *Webhook* → *Editar*.
   Callback URL: la *Production URL* de los nodos Webhook, p. ej.
   `https://n8n.cliente.com/webhook/whatsapp-panaderia-la-espiga`.
   Verify token: el del paso 4. Guardar y suscribir el campo **`messages`**.
8. **Probar**: desde otro teléfono escribirle "hola" al número del comercio. Tiene que llegar
   el menú. Probar "horarios", "dirección", "precios" y "quiero hablar con una persona"
   (tiene que llegar el email al dueño). Ver *Executions* en n8n si algo falla.

Notas:

- El bot solo contesta dentro de la ventana de 24 h que abre el cliente al escribir; no
  manda plantillas ni mensajes salientes. Revisar los precios vigentes de Meta para
  conversaciones de servicio.
- Si el número usa la API, la persona le contesta al cliente desde la bandeja que tenga
  configurada el comercio (por ejemplo la app WhatsApp Business si el número se registró con
  *coexistencia*) o lo llama. Durante la pausa el bot no se mete.
- La memoria de pausas y mensajes vistos es la *static data* del flujo: n8n la guarda solo
  en ejecuciones de producción (flujo activo), no en pruebas manuales.
- Mejora posible: validar la firma `X-Hub-Signature-256` con el *App secret* (hoy cualquiera
  que conozca la URL puede hacer que el bot conteste a un número que ya escribió).
