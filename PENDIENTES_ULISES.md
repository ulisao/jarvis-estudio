# Pendientes para Ulises

Todo lo que los agentes no pueden hacer solos: claves reales, OAuth, pruebas con el
celular, revisiones y aprobaciones. Lo mantiene el Despachante.

> **Para poner todo en marcha seguí [`docs/guia/01-puesta-en-marcha.md`](docs/guia/01-puesta-en-marcha.md).**
> Tiene estos pasos ordenados y corregidos (clave secreta sin `$ # %`, chat id de Telegram antes del webhook,
> `ALLOWED_HOSTS` automático desde `PUBLIC_BASE_URL`). Si algo de acá difiere, vale la guía.

## Urgente

_(nada por ahora)_

## Claves y cuentas

### [0.0] Contratar el VPS
- Por qué: decisión del 2026-10-14, Jarvis corre en un VPS pago y no en la PC de la abuela. Todo lo demás se instala ahí.
- Pasos:
  1. Elegir proveedor y plan: 4 GB de RAM, 20 GB de disco o más, Linux. Referencia (verificá el precio antes de comprar): Hetzner Cloud CX23 (2 vCPU, 4 GB, 40 GB NVMe) ~EUR 5,49/mes (~USD 6-7); alternativa Contabo Cloud VPS S (8 GB) ~USD 7/mes.
  2. Imagen Ubuntu 24.04 LTS, con tu clave SSH cargada.
  3. Anotar la IP pública (se usa en 1.D2) y seguir `docs/guia/01-puesta-en-marcha.md` desde la sección 1.3.
- Costo: ~USD 6-7/mes fijos, **fuera de `core.costs`** (el tope de USD 10 cubre solo las APIs). Total proyectado ~USD 8-9/mes.
- Cómo saber que anduvo: `ssh` al servidor y `docker compose version` da 2.20 o más nuevo.
- Desbloquea: todos los pasos de abajo que se prueban en producción.
- **Estado (2026-10-15): pendiente, es lo siguiente grande.** Hoy Jarvis corre en la PC de desarrollo (anda solo con la PC prendida).
- Mudanza desde la PC (lo que ya está configurado en local y no vive en git):
  1. Copiar el `.env` de la PC al VPS (por `scp`, nunca por git) y pasarlo a prod: `DJANGO_SETTINGS_MODULE=core.settings.prod`, `DJANGO_SECRET_KEY` nuevo.
  2. **Apagar el túnel de la PC antes de prender el del VPS** (`docker compose stop cloudflared` en la PC): con el mismo token, Cloudflare reparte el tráfico entre los dos conectores.
  3. En el VPS: `docker compose up -d` y `set_telegram_webhook --drop-pending`.
  4. Volver a cargar las fuentes de Notion en el admin (viven en la base de datos, no en git; columnas en `docs/CONTEXTO.md`).
  5. Editar el token `jarvisito-pages` de Cloudflare y restringirlo a la IP fija del VPS.
  6. Cuando Google destrabe la facturación: restringir la clave de Places a esa misma IP (1.D2).

### [0.1] Preparar el `.env` de producción y el superusuario
- Por qué: el esqueleto corre sin `.env` (modo dev), pero en el VPS tiene que ir con settings de prod.
- Pasos:
  1. `cp .env.example .env`
  2. En `.env`: `DJANGO_SETTINGS_MODULE=core.settings.prod`, un `POSTGRES_PASSWORD` propio (antes del primer `up`) y `DJANGO_SECRET_KEY` generado con
     `docker compose run --rm --no-deps web python -c "from django.core.management.utils import get_random_secret_key as g;print(g())"`
  3. `docker compose up -d` y `docker compose run --rm web python manage.py createsuperuser`
  4. Cuando exista el túnel (0.4): ajustar `DJANGO_ALLOWED_HOSTS` y `PUBLIC_BASE_URL`.
- Cómo saber que anduvo: entrás a `http://127.0.0.1:8000/admin/` con tu usuario.
- Desbloquea: nada (los agentes siguen con mocks).

### [1.I1] Clave de Anthropic, tope de gasto y precios
- Por qué: el cliente está listo pero sin clave no llama a la API. Los precios de `apps/llm/pricing.py` salen del doc y nadie los verificó contra la tabla oficial (sobre todo Sonnet 5).
- Pasos:
  1. https://console.anthropic.com → Settings → API Keys → Create Key (`jarvis`) → `.env`: `ANTHROPIC_API_KEY=sk-ant-...`
  2. Settings → Limits → Spend limit: USD 10/mes (y alerta por mail en USD 8).
  3. Comparar `PRICES` en `apps/llm/pricing.py` con https://www.anthropic.com/pricing; si difiere, corregir esa tabla (es el único lugar).
  4. `docker compose up -d` para que `web` y `worker` tomen la clave.
- Cómo saber que anduvo: `docker compose run --rm web python manage.py shell -c "from core.contracts.registry import get_llm_client as g; print(g().complete('Decí hola'))"` responde y aparece una fila en Admin → Api costs.
- Desbloquea: nada (todo avanza con mocks).

### [1.D2] Clave de Google Places y alerta de presupuesto
- **Estado (2026-10-15): bloqueado.** Proyecto `jarvis` creado en Google Cloud, pero la cuenta de facturación falla con `OR_BACR2_59`: el antifraude de Google Payments marcó el alta como no autorizada. Hecho/por hacer: escaneo de malware + cambio de contraseña, revisar pay.google.com por verificación de identidad y esperar el mail de revisión. Si vuelve a fallar: tarjeta a nombre del titular de la cuenta, o soporte de facturación.
- Por qué: el cliente está listo pero sin clave no busca.
- Pasos:
  1. console.cloud.google.com → proyecto "jarvis-estudio" con facturación vinculada (Places lo exige aunque quede en el tier gratis).
  2. APIs y servicios → Biblioteca → habilitar **Places API (New)** (no la vieja).
  3. Credenciales → Crear clave de API → Editar: *Restricciones de API* = solo Places API (New); *Restricciones de aplicación* = la IP pública fija del VPS.
  4. `.env`: `GOOGLE_PLACES_KEY=...` y `docker compose up -d`.
  5. Facturación → Presupuestos y alertas: USD 5 con alertas al 50/90/100 %.
  6. Places API (New) → Cuotas: Text Search 60/día y Place Details 60/día (tope por si falla el contador local).
- Cómo saber que anduvo: `docker compose run --rm web python manage.py shell -c "from apps.leads import places; print(places.search('ferretería','Marcos Juárez, Córdoba')[:2])"` devuelve comercios reales.
- Desbloquea: nada (todo avanza con fixtures).

### [3.F4] Token de Cloudflare Pages y una corrida real (~USD 0,05)
- Por qué: el builder está testeado con Cloudflare mockeado; la Direct Upload real no se probó.
- Pasos:
  1. Cloudflare → My Profile → API Tokens → Create Token → Custom: **Account → Cloudflare Pages → Edit**, solo la cuenta del estudio → `CLOUDFLARE_API_TOKEN` en `.env`.
  2. Workers & Pages → panel derecho → Account ID → `CLOUDFLARE_ACCOUNT_ID`.
  3. `docker compose up -d` (levanta también `builder`).
  4. `docker compose run --rm web python manage.py shell -c "from apps.factory.builder import TemplateServiceBuilder as B; from core.contracts.types import ServiceKind as K; d=B().build(K.LANDING, <lead_id>); print(d.preview_url, d.campos_completar, d.error)"`
- Cómo saber que anduvo: la URL abre, responde con `X-Robots-Tag: noindex` y el proyecto `jv-...` aparece en Workers & Pages. Si Cloudflare rechaza la subida, revisar `apps/factory/pages.py::asset_hash` (usa sha256; wrangler usa blake3).
- Después: borrar el proyecto de prueba o esperar el purge de 60 días.
- Desbloquea: los 3 casos reales de 3.Q.

### [4.P2] Autorizar Google Calendar
- Por qué: el calendario real está listo; sin OAuth, la voz usa solo la franja lun–vie 18–21 y no crea eventos.
- Pasos:
  1. Google Cloud Console → habilitar **Google Calendar API**.
  2. OAuth consent screen: External, nombre "Jarvis"; scopes `.../auth/calendar.events` y `.../auth/calendar.freebusy`; tu cuenta como test user. **Ojo:** en modo Testing el refresh token vence a los 7 días; pasala a "In production" sin verificar (uso propio; Google muestra una advertencia al aceptar).
  3. Clients → Create client → **Desktop app** → `.env`: `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` (opcionales: `GOOGLE_CALENDAR_ID`, `GOOGLE_TOKEN_KEY`, `CALENDAR_SLOTS`).
  4. `docker compose run --rm web python manage.py google_calendar_auth` → abrir la URL, aceptar; te redirige a `http://127.0.0.1:8765/?code=...` (que no cargue es normal) → copiar la URL entera.
  5. `docker compose run --rm web python manage.py google_calendar_auth --code '<URL copiada>'` → "Listo: Google Calendar autorizado".
- Cómo saber que anduvo: `... google_calendar_auth --check` → "OK: calendario 'primary' responde…". Un `schedule_callback` desde el widget crea "Llamar a …" en tu calendario.
- Desbloquea: nada.

### [4.P1] Conectar Notion ("Mi Vida - Jarvis")
- Por qué: la lectura está lista pero sin token ni ids de las bases no lee nada.
- Pasos:
  1. https://www.notion.so/my-integrations → New integration → **Internal**, nombre "Jarvis", workspace de "Mi Vida - Jarvis". Capabilities: **Read content** e **Insert content** (sin Update). Sin acceso a emails.
  2. Copiar el *Internal Integration Secret* a `NOTION_TOKEN` en `.env` y `docker compose up -d`.
  3. En Notion, página "Mi Vida - Jarvis" → `···` → Connections → Connect to → "Jarvis".
  4. Para cada base (Académico, Compromisos y agenda, Trabajo, Rutina y hábitos): abrir como página completa → Copy link → pegar en `/admin/personal/notionsource/` en `database_id`.
  5. Revisar nombres de propiedades (título, fecha, estado) y `estados_hechos`; marcar `activo`.
- Cómo saber que anduvo: `docker compose run --rm web python manage.py shell -c "from core.contracts.registry import get_personal_context as g; print(g().today_items(), g().week_deadlines())"` muestra tus items.
- Desbloquea: nada (4.T1 avanza con fakes).
- Escritura (4.P3): pegar también el id (o URL) de la base **Ideas** en `/admin/personal/notionsource/` y compartirla con la integración. Puede quedar inactiva (solo se escribe). Académico y Compromisos y agenda ya son escribibles con el id del paso 4.

### [0.4] Crear el túnel de Cloudflare
- **Estado (2026-10-14): hecho en la PC de desarrollo** con `jarvis.friese.com.ar`. En el VPS hay que repetir los pasos 3–5 (el túnel y las rutas ya existen en Cloudflare). La UI nueva no deja seguir hasta que el conector se conecta: levantar `cloudflared` con Docker (no instalar el `.msi`). En *Published application* la *Service URL* es `http://web:8000`.
- Por qué: Telegram y Vapi necesitan llegar al VPS desde internet.
- Pasos:
  1. Cloudflare Zero Trust → Networks → Tunnels → Create tunnel → Cloudflared, nombre `jarvis`. Copiar el token (lo que va después de `--token`).
  2. En *Public Hostnames*, tres entradas en `jarvis.<dominio>`, todas `HTTP` → `web:8000`, con path `^/healthz$`, `^/tg/.*` y `^/voice/.*` (esta última podés dejarla para cuando prendas la voz). **No** publicar `/admin` ni el hostname sin path (si querés el admin afuera: Cloudflare Access + `ADMIN_VIA_TUNNEL=true`).
  3. `.env`: `CLOUDFLARE_TUNNEL_TOKEN=<token>` y `PUBLIC_BASE_URL=https://jarvis.<dominio>`.
  4. `docker compose --profile tunnel up -d`
  5. Desde los datos del celular: `curl -i https://jarvis.<dominio>/healthz` → 200 `{"status": "ok"}`; `curl -i https://jarvis.<dominio>/admin/` → 404.
- Rotar el token: Refresh token en el dashboard → actualizar `.env` → `docker compose --profile tunnel up -d cloudflared` → probar `/healthz` → revocar el viejo.
- Desbloquea: el webhook real de Telegram (1.T1) y de Vapi (2.V2).

### [1.T1] Crear el bot de Telegram y registrar el webhook
- **Estado (2026-10-14): hecho y probado** (`/start`, `/help`, `/gasto`). Token rotado una vez. En el VPS: copiar las variables `TELEGRAM_*` y volver a correr `set_telegram_webhook`.
- Por qué: el bot está listo pero necesita token, tu chat_id y el túnel (0.4).
- Pasos:
  1. En Telegram, @BotFather → `/newbot` → nombre y usuario terminado en `bot` → copiar el token a `.env` como `TELEGRAM_BOT_TOKEN=`.
  2. Mandarle `/start` a tu bot; abrir `https://api.telegram.org/bot<TOKEN>/getUpdates` y copiar `message.chat.id` a `TELEGRAM_OWNER_CHAT_ID=` (o preguntarle a @userinfobot).
  3. `python3 -c "import secrets; print(secrets.token_urlsafe(32))"` → `TELEGRAM_WEBHOOK_SECRET=`.
  4. `PUBLIC_BASE_URL=https://<dominio-del-túnel>` y ese host en `DJANGO_ALLOWED_HOSTS`.
  5. `docker compose up -d` y `docker compose run --rm web python manage.py set_telegram_webhook --drop-pending`.
- Cómo saber que anduvo: `/start` desde tu cuenta responde; desde otra cuenta, silencio.
- Desbloquea: nada (todo avanza con fakes).

### [9] Poner en marcha las consultas de la web (cuando la Fase 9 esté mergeada)
- Por qué: la web del estudio (`sitio/`) manda las consultas a Jarvis, y Sonnet arma un plan en Notion.
- Pasos:
  1. **Notion:** crear una base "Planes" dentro de "🧠 Jarvis" y compartirla con la integración. Propiedades: `Plan` (título; **no** la llames `Nombre`, porque ese nombre lo usa el nombre del cliente), y opcionales `Nombre`, `Negocio` y `Contacto` (texto), `Necesidad`, `Canal` y `Estado` (select; las opciones se crean solas). Las que no existan se omiten. En el admin → Fuentes de Notion: nueva fuente llamada `Planes` con el id de la base (no hace falta marcarla activa ni escribible).
  2. **Túnel:** en Cloudflare Zero Trust → Tunnels → `jarvis` → Public Hostnames, agregar `jarvis.friese.com.ar` path `^/api/ulisao/.*` → `HTTP web:8000`.
  3. **Pages:** `npx wrangler pages deploy sitio --project-name ulisao-estudio` (ver `sitio/README.md`). En el proyecto → Custom domains → agregar tu dominio **primero**; después el CNAME (subdominio) o los nameservers en Cloudflare (dominio raíz).
  4. **`.env`:** `CONSULTAS_ORIGINS=https://<tu-dominio>` y `docker compose up -d` (aplica la migración `consultas/0001`).
- Cómo saber que anduvo: una consulta de prueba desde la web llega por Telegram, y unos minutos después llega el link al plan en Notion con su costo (`/gasto`).

### [9] Fábrica apagada: estos pendientes ya no hacen falta
- [8.Q] landing a medida, [7.F2] fotos de stock, [3.T1] `/armar` real, [3.F1] Lighthouse y [3.F2] bot de n8n quedan sin efecto mientras `FABRICA_ACTIVA=false`.

## Revisiones y checkpoints

### [0.3] Revisar los contratos
- Por qué: todo lo que viene programa contra `docs/CONTRATOS.md`; se amplió respecto del doc original (ver `docs/decisiones.md` [0.3]).
- Pasos: leer `docs/CONTRATOS.md` en la rama `integracion`; mirar sobre todo los estados de lead, `pending_for_brief` y los puertos nuevos `CallLog` y `PersonalWriter`.
- Cómo saber que anduvo: si algo no te cierra, anotalo; se cambia vía Despachante.
- Desbloquea: nada (los agentes ya siguen con estos contratos).

### [3.F2] Revisar el flujo del bot de WhatsApp en tu n8n
- Por qué: el flujo importa en un n8n limpio, pero no se probó con WhatsApp real.
- Pasos: 1) `npm ci --prefix templates_repo/bot_whatsapp && npm run render --prefix templates_repo/bot_whatsapp` 2) en tu n8n: Import from File → `templates_repo/bot_whatsapp/dist/flow.json` 3) revisar nodos y textos. Para conectarlo a un cliente real, seguir `templates_repo/bot_whatsapp/README.md` (credencial Header Auth con el token de sistema de Meta, verify token propio, SMTP, webhook en Meta con el campo `messages`).
- Cómo saber que anduvo: desde otro teléfono, "horarios", "dirección", "precios" y "quiero hablar con una persona" responden bien y llega el email al dueño.
- Desbloquea: nada.

## Pruebas reales

### [1.Q] Corrida real mínima de la Fase 1 (gasta centavos)
- Por qué: medir el costo real de 1 búsqueda + 1 batch con tus claves.
- Pasos: 1) `GOOGLE_PLACES_KEY` y `ANTHROPIC_API_KEY` en `.env` (Telegram opcional)  2) `docker compose up -d postgres redis`  3) `docker compose run --rm web python manage.py migrate`  4) `docker compose run --rm -T -e SMOKE_RUBRO="ferretería" -e SMOKE_LOCALIDAD="Marcos Juárez, Córdoba" web python manage.py shell < tests/e2e/smoke_fase1.py` (agregá `-e SMOKE_TELEGRAM=1` para recibir el brief). Espera el batch hasta 90 min.
- Cómo saber que anduvo: imprime scores, filas de `ApiCost` y `TOTAL corrida: USD ...`. Anotá ese total en `PROGRESS.md` (1.Q) y revisá si los scores tienen sentido.
- Desbloquea: nada; es el insumo para el criterio de corte de la Fase 1.

### [3.T1] Probar `/armar` con un lead real
- Requiere: bot de Telegram (1.T1) y token de Cloudflare Pages (3.F4).
- Pasos: 1) en Telegram, `/armar landing <nombre o id de un lead>` → "Sí, armar"  2) esperar el preview  3) `/armar bot <lead>` y bajar el JSON desde el admin (Entregables).
- Cómo saber que anduvo: llega el link de preview con los `[COMPLETAR]` listados y el gasto aparece en `/gasto`.
- Desbloquea: nada; lo repite 3.Q.

### [3.F1] Medir Lighthouse de la plantilla landing
- Por qué: el criterio es > 90 en móvil y en el entorno de los agentes no hay Chrome.
- Pasos: 1) `npm ci --prefix templates_repo/landing && npm run build --prefix templates_repo/landing`  2) `npx serve -l 4173 templates_repo/landing/out`  3) en otra terminal `npx lighthouse http://localhost:4173/ --form-factor=mobile --view` (necesita Chrome/Chromium)
- Cómo saber que anduvo: las 4 categorías > 90. Si alguna no llega, anotalo y se corrige.
- Desbloquea: nada.

### [4.T2] Medir el lenguaje natural con mensajes reales
- Por qué: el criterio es que entienda bien 8 de cada 10 mensajes de texto; con mocks no se puede medir.
- Requiere: bot de Telegram (1.T1), clave de Anthropic (1.I1) y Notion (4.P1).
- Pasos: mandale 10 mensajes variados en texto libre (preguntas sobre tu día, "anotá que…", ideas) y contá cuántos interpretó bien.
- Cómo saber que anduvo: 8/10 o más. Si no llega, anotá los que falló para ajustar el prompt.

### [4.Q] Checklist legal a mano
- Por qué: lo automatizable ya se verificó (ver `docs/decisiones.md` [4.Q]); lo demás es criterio tuyo.
- Pasos: revisar el uso real de la lista de leads contra la Ley 26.951 (Registro No Llame) y los términos de Google Places sobre guardar datos.
- Cómo saber que anduvo: anotás en `PROGRESS.md` (4.Q) que está revisado o qué hay que cambiar.

## Para más adelante: voz (decisión del 2026-10-01)

Vapi y la voz local quedan apagados hasta que Jarvis se pague solo. Sin `VAPI_PUBLIC_KEY`
el widget responde `enabled: false` y no gasta nada; sin `--profile voice` no arrancan
Whisper ni Piper. Nada de esto bloquea el resto. Cuando se prenda, seguir estos pasos en orden.

### [2.V1] Subir el asistente a Vapi
- Por qué: la config está como código pero necesita la clave privada de Vapi; los nombres de algunos campos no se verificaron contra la API real.
- Pasos:
  1. dashboard.vapi.ai → Organization → API Keys: privada → `VAPI_PRIVATE_KEY`, pública → `VAPI_PUBLIC_KEY` en `.env`.
  2. `python3 -c "import secrets; print(secrets.token_urlsafe(32))"` → `VAPI_WEBHOOK_SECRET`. `PUBLIC_BASE_URL` = URL https del túnel.
  3. Si Vapi lo pide: Provider Credentials → Anthropic con una clave de Anthropic.
  4. `docker compose run --rm web python manage.py sync_vapi_assistant --dry-run` (revisar el JSON) y después sin `--dry-run` → "Asistente creado: Jarvis Estudio (<id>)". Una segunda corrida → "Sin cambios".
  5. Si la API devuelve 400, el comando muestra qué campo; los dudosos son `server.headers`, `artifactPlan.recordingEnabled`, `model.model` (puede pedir el id con fecha), `voice` (azure `es-AR-ElenaNeural`) y `messagePlan`.
- Cómo saber que anduvo: en Assistants → Jarvis Estudio se ven la primera frase, Haiku, Deepgram `es`, 300 s / 20 s, grabación activada, Server URL `https://.../voice/webhook` y las 3 tools. "Talk to Assistant" responde (las tools funcionan recién con 2.V2 + túnel).
- Desbloquea: nada (2.V2+ avanzan con payloads grabados).

### [2.Q] Las 20 llamadas de prueba (checkpoint Fase 2)
- Por qué: el criterio de corte de la Fase 2 (latencia, comprensión del acento, < USD 0,15/min) lo decidís vos.
- Requiere: [2.V1], [2.V4], túnel y bot.
- Pasos: 1) `docker compose exec web python manage.py sync_vapi_assistant` y verificar `https://jarvis.<dominio>/voice/status` → `enabled: true`  2) 20 llamadas desde `https://jarvis.<dominio>/voice/widget/demo.html` (amigos/familia; algunas "hablar ahora", otras agendar, alguna que corte)  3) después de cada una, completar `tests/e2e/planilla_llamadas_fase2.csv` (quién, latencia 1–5, errores de comprensión con ejemplo, tools OK, notas)  4) `docker compose exec -T -e RESUMEN_N=20 web python manage.py shell < tests/e2e/resumen_llamadas.py` y pegar duración/costo/costo por minuto.
- Decisión: si latencia y comprensión son aceptables y < USD 0,15/min, el botón queda activo; si no, se apaga. Anotalo en `PROGRESS.md` (2.Q).

### [2.V4] Llamada real desde el celular
- Por qué: el widget está testeado con Vapi falso; falta una llamada real de punta a punta.
- Requiere: túnel (0.4), bot de Telegram (1.T1) y asistente subido (2.V1).
- Pasos:
  1. Abrir `https://cdn.jsdelivr.net/npm/@vapi-ai/web@2.3.8/+esm` en el navegador: tiene que devolver JS. Si no, cambiar `SDK_VERSION` en `web_widget/jarvis-voice.js` por la última 2.x de npm.
  2. `.env`: `VOICE_WIDGET_ORIGINS=https://www.<estudio>.com,https://<estudio>.com`, `VOICE_WHATSAPP_URL=https://wa.me/549XXXXXXXXXX`; `docker compose up -d`.
  3. En el celular con datos móviles: `https://jarvis.<dominio>/voice/widget/demo.html` → tocar, aceptar micrófono, pedir "que me llamen" y "hablar ahora", cortar.
  4. En la web del estudio, antes de `</body>`: `<script src="https://jarvis.<dominio>/voice/widget/jarvis-voice.js" data-status-url="https://jarvis.<dominio>/voice/status" defer></script>` y repetir.
- Cómo saber que anduvo: llamada en Call Logs de Vapi con las tools respondiendo; en Telegram el "🔴 Quiere hablar ahora" y el resumen al cortar; en el admin el `Call` y el lead.
- Desbloquea: las 20 llamadas de prueba de 2.Q.

### [4.P4] Probar la voz local en el VPS
- Por qué: se midió en la máquina de desarrollo; un VPS de 4 GB puede ser más lento y queda justo de RAM.
- Pasos: 1) `docker compose up -d --build stt tts` (baja ~500 MB de Whisper y ~110 MB de Piper la primera vez)  2) esperar `healthy` en `docker compose ps`  3) `docker compose run --rm web python manage.py voice_selftest`  4) si dice `LENTO`, poner `WHISPER_MODEL=base` en `.env` y `docker compose up -d stt`.
- Cómo saber que anduvo: el selftest muestra la transcripción y un tiempo < 15 s para 30 s de audio.
- Desbloquea: nada.
