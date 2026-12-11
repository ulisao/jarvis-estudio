# Pendientes para Ulises

Todo lo que los agentes no pueden hacer solos: claves reales, OAuth, pruebas con el
celular, revisiones y aprobaciones. Lo mantiene el Despachante. Última limpieza: 2026-10-21 (sección nueva: 2026-12-06).

> Para instalar desde cero seguí [`docs/guia/01-puesta-en-marcha.md`](docs/guia/01-puesta-en-marcha.md).
> Si algo de acá difiere, vale la guía.

**Ya hecho en la PC de desarrollo** (no hay que repetirlo salvo al mudarse al VPS, ver [0.0]):
clave de Anthropic, bot de Telegram con webhook, túnel `jarvis.friese.com.ar`, Notion (fuentes
cargadas en el admin), token de Cloudflare Pages y Apify.

## Auditoría 2026-12 (PRs 12 a 20)

Mergeá en el orden que quieras. Después de cada merge: `git pull` y lo que diga la tabla.
Si hay migraciones: `docker compose run --rm web python manage.py migrate`. Siempre al final:
`docker compose up -d --force-recreate web worker beat` y Ctrl+Shift+R en el panel.

| PR | Migración | Rebuild | Qué más hacer vos |
| --- | --- | --- | --- |
| 12 · Tests en GitHub | no | no | Nada (mirá la pestaña Actions) |
| 13 · Pantalla Sistema | sí (`sistema/0001`) | no | Nada |
| 14 · Avisos en el panel | sí (`bot/0001`) | no | Nada. `AVISOS_TELEGRAM=true` solo si querés copia por Telegram |
| 15 · Bandeja con botones | sí (`estudio/0008`) | no | Nada |
| 16 · Publicar en Instagram | sí (`marketing/0006`) | no | Meta: permiso `instagram_content_publish` + token nuevo en `INSTAGRAM_ACCESS_TOKEN`. Cloudflare: path `^/ig/.*` → `HTTP web:8000` en el host público. `.env`: `IG_PUBLICAR_ACTIVO=true` |
| 17 · Resultado de visitas | sí (`leads/0008`) | no | Nada |
| 18 · Presupuesto automático | no | no | `.env`: `PRESUPUESTO_PRECIO_HORA_ARS=<tu precio>` |
| 19 · Backup a Drive | no | **sí** (`docker compose build`) | `.env`: `BACKUP_DRIVE_ACTIVO=true` |
| 20 · Quitar lo que sobra | no | no | Si el `.env` dice `PERSONAL_BACKEND=notion`, avisar antes |
| Jarvis aprende de tus correcciones (2026-12-11) | sí (`leads/0009`, `marketing/0007`) | no | Nada. Descartá con motivo y mirá Leads → "Lo que aprendió" |

## Seguridad (blindaje 2026-10-28)

Rama `seguridad/blindaje` (sin mergear ni pushear). Detalle de cada cambio en `docs/decisiones.md`
(líneas `[seguridad]` y `[confiabilidad Rn]`). **El orden importa:** lo de la parte A va antes del
`git pull`, o algo no arranca.

### A. Antes del `git pull` en el servidor
1. En `~/jarvis-estudio/.env` del servidor:
   - `ADMIN_HOSTS=jarvis-admin.friese.com.ar` — sin esto el admin y el panel por el túnel dan 404
     (`ADMIN_VIA_TUNNEL=true` solo ya no alcanza; después de deployar se puede borrar).
   - `PANEL_BASE_URL=https://jarvis-admin.friese.com.ar` (con `PERSONAL_BACKEND=db`: si no, los links "Plan listo" dan 404).
   - `REDIS_PASSWORD=<valor>` con `python3 -c "import secrets; print(secrets.token_hex(32))"`. Si el `.env`
     tiene `REDIS_URL`, borrala (se arma sola con la contraseña). Prod no arranca sin ella.
   - Postgres: si `POSTGRES_PASSWORD` falta o vale `jarvis`, prod no arranca. Generá una con `token_hex(32)` y,
     **antes de deployar**, cambiala en la base:
     `docker compose exec postgres psql -U jarvis -d jarvis -c "ALTER USER jarvis PASSWORD '<nueva>'"`;
     después `POSTGRES_PASSWORD=<nueva>` en el `.env` (si hay `DATABASE_URL`, actualizala o borrala).
   - Si está `GOOGLE_OAUTH_CLIENT_ID`: `GOOGLE_TOKEN_KEY=<valor actual de DJANGO_SECRET_KEY>` si ya autorizaste
     Google Calendar (da la misma clave y el token se sigue leyendo), o uno al azar si no. Prod no arranca sin ella.
   - Confirmar `DJANGO_SETTINGS_MODULE=core.settings.prod` (dev ya no arranca con el túnel).
   - Opcionales (tienen default): `INSTALL_DEV=false` (imagen sin pytest), `CONSULTAS_MAX_POR_DIA=30`,
     `PLANES_TOPE_MENSUAL_USD=3`, `APIFY_TOPE_MENSUAL_USD=5`, `CONSULTAS_RETENCION_DIAS=365`.
2. `chmod 600 ~/jarvis-estudio/.env`.
3. Los contenedores ya no corren como root (uid 1000): `sudo chown -R 1000:1000 ~/jarvis-estudio/media ~/jarvis-estudio/builds`.

### B. Deploy
4. `cd ~/jarvis-estudio && git pull && docker compose up -d --build` (Django 5.2.18, cryptography 50, migración
   `consultas/0003`; el servicio `migrate` corre antes que web, worker y beat).
5. `docker compose exec web python manage.py check --deploy`: no tiene que salir `jarvis.E001` (panel en el host
   público); `jarvis.W003` si falta `CONSULTAS_ORIGINS` (ver [9]).
6. Probar: `/start` en Telegram, `https://jarvis-admin.friese.com.ar/panel/` (Access + login) y
   `https://jarvis.friese.com.ar/healthz?deep=1` → `{"status": "ok", "db": "ok", "cache": "ok"}`.

### C. Después del deploy
7. ✅ (hecho) **Rotar el secreto del webhook de Telegram** (el viejo iba en la URL y quedó en el access log):
   `python3 -c "import secrets; print(secrets.token_urlsafe(32))"` → `TELEGRAM_WEBHOOK_SECRET=<nuevo>` en `.env` →
   `docker compose up -d` → `docker compose run --rm web python manage.py set_telegram_webhook` (ahora registra
   `/tg/webhook/`, con el secreto solo en el header) → probar `/start`. La ruta vieja `/tg/<secreto>` sigue
   andando hasta este paso; después se puede borrar de `apps/bot/urls.py`.
8. ✅ (hecho) **Rotar el token del túnel**: en esta sesión un `docker compose config` lo imprimió en la terminal local (no
   quedó en git). Cloudflare Zero Trust → Networks → Tunnels → `jarvis` → *Refresh token* → nuevo
   `CLOUDFLARE_TUNNEL_TOKEN` en el `.env` → `docker compose --profile tunnel up -d cloudflared` → `/healthz`
   desde el celular.
9. Monitoreo: en healthchecks.io (gratis) crear un check "jarvis" (período 10 min, gracia 20) y poner
   `HEALTHCHECK_PING_URL=https://hc-ping.com/<uuid>` en `.env` → `docker compose up -d`. Si deja de llegar, mail.
10. Backups: seguir `docs/guia/01-puesta-en-marcha.md` §6.2 (clave de `age` en la PC, `sudo apt -y install age`
    en el servidor, cron con `scripts/backup.sh`, `BACKUP_AGE_RECIPIENT` y `BACKUP_PING_URL` de otro check de
    healthchecks.io con período de 1 día). Sacar el cron viejo del `pg_dump`. Traer copias a la PC una vez por
    semana y hacer el simulacro de restauración una vez por mes (§6.3).
11. Servidor: `docs/guia/05-oracle-cloud.md` §3 (frase de paso en la clave SSH) y §5 (SSH sin contraseña ni root,
    fail2ban, unattended-upgrades con reinicio a las 05:00). Una vez por mes, imágenes al día (§9).
12. Cloudflare: `docs/guia/05-oracle-cloud.md` §10 — regla WAF `tg-solo-telegram` (POST `/tg/*` solo desde
    149.154.160.0/20 y 91.108.4.0/22) y rate limit de `POST /api/ulisao/` (5 cada 10 s por IP).
13. Telegram: `@BotFather` → `/setjoingroups` → el bot → **Disable**.
14. `.env.example` (los agentes no lo pueden editar): agregar al final
    ```
    # Seguridad y confiabilidad (2026-10-28)
    ADMIN_HOSTS=
    ALLOW_DEV_WITH_TUNNEL=false
    REDIS_PASSWORD=
    BUILDER_TOKEN=
    INSTALL_DEV=true
    CONSULTAS_MAX_POR_DIA=30
    CONSULTAS_RETENCION_DIAS=365
    PLANES_TOPE_MENSUAL_USD=3
    APIFY_TOPE_MENSUAL_USD=5
    HEALTHCHECK_PING_URL=
    ```
    y marcar `ADMIN_VIA_TUNNEL` como viejo (ya no abre nada sin `ADMIN_HOSTS`).
15. PC de desarrollo: el `.env` local tiene `CLOUDFLARE_TUNNEL_TOKEN` y `PUBLIC_BASE_URL` https, así que
    `core.settings.dev` ya no arranca: sacalos del `.env` local (o `ALLOW_DEV_WITH_TUNNEL=true`, solo para probar,
    nunca con el túnel del servidor levantado). En Docker de Windows `chown` no persiste: si `media/` o `builds/`
    dan "Permission denied", `docker compose run --rm --no-deps --user root web chmod -R a+rwX /app/media /app/builds`.
16. Antes de mergear a `integracion`: revisar la rama (un commit por hallazgo) y correr la suite en Docker.

### D. Cuando se prenda la Fábrica (hoy apagada)
- `BUILDER_TOKEN=<token_hex(32)>` en el `.env` (lo usan el worker y el builder) y
  `docker compose --profile fabrica up -d builder`. El volumen viejo quedó de root: `docker volume rm jarvis-estudio_factory_npm_cache`.
- Subir `next` (>= 16.4.1) en `templates_repo/landing/package.json` **y** regenerar su `package-lock.json`
  (`npm install` en esa carpeta; `npm ci` exige que coincidan).
- Sumar `Pillow` fijada a `requirements.txt` (achica las fotos de Instagram; hoy se pasan tal cual).

### E. A futuro (recomendado)
- **Turnstile** de Cloudflare en el chat de la web: widget en `sitio/` + verificación en `POST /api/ulisao/consultas/`.
- Verificar el `Cf-Access-Jwt-Assertion` de Access en Django (hoy no: PyJWT no está entre las dependencias).

## Leads: 70 por semana + Instagram automático

Rama `leads/instagram-auto`, encima de `seguridad/blindaje` (sin mergear ni pushear): va **después** de los
pasos de "Seguridad" de arriba. Detalle en `docs/decisiones.md` (líneas `[leads-ig]`). Qué cambia: la
prospección de Apify trae ~70 lugares por semana (14 búsquedas que rotan entre las 66 activas, ~USD 0,36 en vez de
1,66) y, después del resumen de siempre, busca el Instagram de los leads de la corrida (lo que enlaza su web o
Google, validado contra el lead) y manda un segundo resumen con confirmados, dudosos, no encontrados y lo que gastó
Apify. En el panel, la ficha del lead muestra su Instagram (foto, bio y las 6 fotos más nuevas). `/ig <lead>` lo
busca a mano y `/ig <lead> @usuario` lo corrige; ahora anda con la Fábrica apagada.

1. Deploy: `git pull && docker compose up -d --build` (migración `leads/0006`; los leads que ya tenían Instagram
   cargado a mano quedan `confirmado`). Sin variables nuevas obligatorias: todo tiene default.
2. Opcionales en `.env` (estos son los defaults): `PROSPECCION_LUGARES_SEMANALES=70` (0 = no prospecta),
   `IG_AUTO_ACTIVO=true` (false = solo con `/ig`), `IG_CANDIDATOS_MAX=1` (perfiles que se leen por lead; **con 2
   el peor mes pasa el tope de Apify**). Sumarlas también a `.env.example` (los agentes no lo pueden editar).
3. `PANEL_BASE_URL=https://jarvis-admin.friese.com.ar` (ya está en la parte A de Seguridad): los avisos de `/ig`
   traen el link a la ficha del panel.
4. Primera prueba (centavos): `/ig <id>` sobre un lead que conozcas (sin usuario) → llega el aviso con el resultado
   → abrir la ficha en el panel y ver la tarjeta de Instagram. Después `/ig <id> @usuario` con el usuario correcto si
   no acertó.
5. Primera corrida real: esperar el domingo o `/buscar ahora` (ahora avisa hasta ~USD 0,95 entre Maps e Instagram).
   Al rato llega el segundo resumen ("📸 Instagram de la prospección"). Revisar los **dudosos** en el panel y
   corregir con `/ig <id> @usuario` los que no sean.
6. Medir el gasto real: Apify Console → Billing/Usage después de la primera corrida, contra `/gasto`. Google
   (USD 0,0055 por búsqueda) y el perfil (0,0026; se registra 0,003) se verificaron el 2026-10-29 en el plan Free;
   Maps (0,005 por lugar + 0,007 por arranque) es la estimación de siempre. Esperado ~USD 3,5/mes; peor caso 4,76
   un mes de 5 domingos, bajo el tope propio de USD 5. Si Apify cobra distinto, corregir las constantes (`maps_apify`, `google_apify`,
   `instagram.ESTIMATE_USD` y las de `apps/bot/handlers/commands_prospect.py`).
7. Calibrar a las 2–3 semanas: cuántos quedan confirmados/dudosos/no encontrados y si hubo algún confirmado
   equivocado. Los umbrales y pesos están en `apps/leads/ig_match.py` (constantes con nombre).
8. Los 185 leads que ya estaban sin revisar no se buscan solos (solo los de cada corrida): `/ig <id>` antes de
   contactarlos (~USD 0,01 cada uno).
9. Ojo dentro de ~5 semanas: cuando la rotación da la vuelta, cada búsqueda devuelve casi los mismos 5 primeros
   lugares de Maps y salen pocos leads nuevos. Sumar búsquedas (admin → búsquedas) o subir
   `APIFY_MAPS_MAX_PER_SEARCH` (y `PROSPECCION_LUGARES_SEMANALES` para que no suba el volumen).
10. Disco: ~1,2 MB de fotos por lead con Instagram (sin Pillow se guardan tal cual): ~200 MB por mes en `media/`.
    El backup no incluye `media/` (se pueden volver a bajar con `/ig <id>`).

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
  3. En el `.env` del servidor: `PERSONAL_BACKEND=db` y `PANEL_BASE_URL=https://jarvis-admin.friese.com.ar` (si no, los links "Plan listo" van al host público y dan 404; `manage.py check --deploy` lo marca como `jarvis.E001`) → `docker compose up -d` (recrea web, worker y beat).
  4. Cloudflare: no hace falta nada. `jarvis-admin.friese.com.ar` está publicado entero (sin path) hacia `web:8000` y la app de Access "jarvis-admin" (política "Solo Ulises") cubre todo el hostname, así que `/panel` y `/static` ya pasan protegidos (verificado el 2026-10-27).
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
