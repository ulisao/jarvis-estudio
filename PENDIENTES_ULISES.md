# Pendientes para Ulises

Todo lo que los agentes no pueden hacer solos: claves reales, OAuth, pruebas con el
celular, revisiones y aprobaciones. Lo mantiene el Despachante. Última limpieza: 2026-10-21.

> Para instalar desde cero seguí [`docs/guia/01-puesta-en-marcha.md`](docs/guia/01-puesta-en-marcha.md).
> Si algo de acá difiere, vale la guía.

**Ya hecho en la PC de desarrollo** (no hay que repetirlo salvo al mudarse al VPS, ver [0.0]):
clave de Anthropic, bot de Telegram con webhook, túnel `jarvis.friese.com.ar`, Notion (fuentes
cargadas en el admin), token de Cloudflare Pages y Apify.

## Lo próximo

### [9] Terminar la puesta en marcha de las consultas de la web
- **Hecho el 2026-10-21:** suite en Docker en verde, base "Planes" en Notion (cargada en el admin), ruta `^/api/ulisao/.*` en el túnel, web publicada en https://ulisao-estudio.pages.dev, precios de Anthropic verificados y prueba de punta a punta OK (2 consultas de prueba → 2 planes en Notion, USD 0,05 y 0,03).
- Lo que falta (a los agentes no se les permite editar `.env*`):
  1. **`.env`:** agregar `CONSULTAS_ORIGINS=https://estudiobaretta.com.ar,https://www.estudiobaretta.com.ar,https://ulisao-estudio.pages.dev` y correr `docker compose up -d`. Sin esto, el navegador bloquea el envío desde la web (CORS) y el chat ofrece WhatsApp.
  2. **`.env.example`:** agregar al final:
     ```
     # Fase 9: Ulisao
     FABRICA_ACTIVA=false
     CONSULTAS_ORIGINS=
     CONSULTAS_MAX_POR_IP_HORA=5
     PLANES_MAX_POR_DIA=10
     ```
  3. **Borrar las pruebas:** en Notion, las páginas "Prueba de Ulisao (borrar)", "Plan — Prueba — Bot de WhatsApp" y "Plan — Rotisería Ñandú (borrar) — Otra necesidad"; en el admin → Consultas, la #1 y la #2.
  4. **Dominio `estudiobaretta.com.ar`:** en NIC Argentina → Mis dominios → Delegar, cargar los nameservers `brit.ns.cloudflare.com` y `mack.ns.cloudflare.com` (y sacar cualquier otro). La zona ya está creada en Cloudflare (plan Free) y el dominio y el `www` ya están asociados al proyecto de Pages: se activan solos cuando Cloudflare vea los nameservers (minutos u horas).
- Cómo saber que anduvo: una consulta desde https://estudiobaretta.com.ar llega por Telegram y después el link al plan.
- Después: leé un plan real y decime qué ajustar del prompt (`apps/llm/prompts/work_plan.md`).

## Bloqueado por Google

### [1.D2] Clave de Google Places
- **Estado (2026-10-15): bloqueado.** La cuenta de facturación falla con `OR_BACR2_59` (antifraude de Google Payments). Por hacer: revisar pay.google.com por verificación de identidad y esperar el mail de revisión. Si vuelve a fallar: tarjeta a nombre del titular de la cuenta, o soporte de facturación.
- Por qué: **sin esto la prospección de leads, que es lo principal del bot, no busca nada.**
- Pasos (cuando destrabe):
  1. console.cloud.google.com → proyecto con facturación vinculada (Places lo exige aunque quede en el tier gratis).
  2. APIs y servicios → Biblioteca → habilitar **Places API (New)**.
  3. Credenciales → Crear clave de API → *Restricciones de API* = solo Places API (New); *Restricciones de aplicación* = la IP fija del VPS (si todavía no hay VPS, dejala sin restricción de IP y restringila después).
  4. `.env`: `GOOGLE_PLACES_KEY=...` y `docker compose up -d`.
  5. Facturación → Presupuestos y alertas: USD 5 con alertas al 50/90/100 %.
  6. Places API (New) → Cuotas: Text Search 60/día y Place Details 60/día.
- Cómo saber que anduvo: `docker compose run --rm web python manage.py shell -c "from apps.leads import places; print(places.search('gimnasio','Marcos Juárez, Córdoba')[:2])"` devuelve comercios reales.

### [4.P2] Autorizar Google Calendar
- Por qué: sin OAuth, "Hoy" y el brief no ven tu calendario.
- Pasos:
  1. Google Cloud Console → habilitar **Google Calendar API**.
  2. OAuth consent screen: External, nombre "Ulisao"; scopes `.../auth/calendar.events` y `.../auth/calendar.freebusy`; tu cuenta como test user. **Ojo:** en modo Testing el refresh token vence a los 7 días; pasala a "In production" sin verificar (uso propio).
  3. Clients → Create client → **Desktop app** → `.env`: `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`.
  4. `docker compose run --rm web python manage.py google_calendar_auth` → abrir la URL, aceptar; te redirige a `http://127.0.0.1:8765/?code=...` (que no cargue es normal) → copiar la URL entera.
  5. `docker compose run --rm web python manage.py google_calendar_auth --code '<URL copiada>'`.
- Cómo saber que anduvo: `... google_calendar_auth --check` → "OK: calendario 'primary' responde…".

## Servidor

### [0.0] Mudar Jarvis a Oracle Cloud (gratis)
- Por qué: hoy Jarvis anda solo con la PC prendida; la web del estudio manda consultas a cualquier hora. Decisión del 2026-10-21: máquina **Always Free** de Oracle (Ampere A1, ARM), USD 0.
- Pasos: seguir **[`docs/guia/05-oracle-cloud.md`](docs/guia/05-oracle-cloud.md)** de arriba abajo: cuenta (home region São Paulo) → Pay As You Go + budget de USD 1 → clave SSH → máquina Ampere 2 OCPU / 12 GB → Docker → deploy key de GitHub → `.env` y backup de la base desde la PC → apagar la PC → levantar en el servidor.
- Lo más probable que falle: "Out of capacity" al crear la máquina (guía, sección 4: otro dominio de disponibilidad, 1 OCPU / 6 GB o reintentar de madrugada).
- Cómo saber que anduvo: con la PC apagada, `/start` responde y una consulta desde la web llega con su plan.
- Después: restringir el token de Cloudflare Pages (y la clave de Places, cuando exista) a la IP pública de la máquina.

### [11] Prender el panel en el servidor
- Por qué: el panel (`/panel/`) reemplaza a Notion para lo del negocio; en el servidor todavía no está.
- Pasos:
  1. En el servidor: `cd ~/jarvis-estudio && git pull && docker compose up -d --build` (web corre `migrate` al arrancar).
  2. `docker compose exec web python manage.py importar_notion --dry-run` y, si los números cierran, sin `--dry-run`.
  3. En el `.env` del servidor: `PERSONAL_BACKEND=db` → `docker compose up -d` (recrea web, worker y beat).
  4. Cloudflare Zero Trust → Tunnels → `jarvis` → Public Hostnames: en `jarvis-admin.friese.com.ar` sumar los paths `^/panel` y `^/static` (service `HTTP` → `web:8000`), dentro de la misma app de Access "Solo Ulises".
- Cómo saber que anduvo: `https://jarvis-admin.friese.com.ar/panel/` pide Access, después el login del admin, y muestra el inicio; una idea mandada por Telegram aparece en Ideas; `https://jarvis.friese.com.ar/panel/` da 404.
- Después: dejar Notion de solo lectura dos semanas como respaldo y recién ahí dejar de usarlo.

## Pruebas reales

### [1.Q] Corrida real mínima de prospección (gasta centavos)
- Requiere: [1.D2].
- Pasos: `docker compose run --rm -T -e SMOKE_RUBRO="gimnasio" -e SMOKE_LOCALIDAD="Marcos Juárez, Córdoba" web python manage.py shell < tests/e2e/smoke_fase1.py` (agregá `-e SMOKE_TELEGRAM=1` para recibir el brief). El batch puede tardar hasta 90 min.
- Cómo saber que anduvo: imprime scores y `TOTAL corrida: USD ...`. Anotá ese total en `PROGRESS.md` (1.Q) y fijate si los scores tienen sentido.

### [4.T2] Medir el lenguaje natural con mensajes reales
- Pasos: mandale al bot 10 mensajes variados en texto libre (preguntas sobre tu día, "anotá que…", ideas) y contá cuántos interpretó bien.
- Cómo saber que anduvo: 8/10 o más. Si no llega, anotá los que falló para ajustar el prompt.

### [4.Q] Checklist legal a mano
- Pasos: revisar el uso de la lista de leads contra la Ley 26.951 (Registro No Llame) y los términos de Google Places sobre guardar datos. Ahora suma la web: la consulta guarda nombre y contacto del cliente (la IP solo hasheada); conviene una línea de privacidad en la web, que ya dice "Tus datos se usan solo para responderte".
- Cómo saber que anduvo: anotás en `PROGRESS.md` (4.Q) que está revisado o qué hay que cambiar.

## Para más adelante

### Voz (en pausa desde el 2026-10-01)
Vapi y la voz local quedan apagados hasta que Ulisao se pague solo; no bloquean nada. Cuando se
prenda: pasos [2.V1] (subir el asistente con `sync_vapi_assistant`, renombrándolo a Ulisao en
`apps/voice/assistant.json`), [2.V4] (llamada real desde el celular), [2.Q] (20 llamadas de prueba,
criterio < USD 0,15/min) y [4.P4] (voz local en el VPS). El detalle está en el historial de este
archivo (`git log -p PENDIENTES_ULISES.md`) y en `docs/guia/`. En la web: completar `vapi` en
`sitio/js/config.js` y sumar los orígenes de Vapi a `sitio/_headers`.

### Fábrica (apagada desde el 2026-10-21)
`/armar`, `/ig` y las landings automáticas quedan apagados (`FABRICA_ACTIVA=false`). Sus pruebas
pendientes (landing a medida, fotos de stock, Lighthouse, bot de n8n) no hacen falta mientras siga así.
