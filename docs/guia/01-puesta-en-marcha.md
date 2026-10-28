# Puesta en marcha de Jarvis

Guía paso a paso desde cero hasta la primera prueba real. Está pensada para alguien que no
escribió el código (ver [02 — Arquitectura](02-arquitectura.md) para el mapa del sistema),
y ordena lo que hoy está repartido en `PENDIENTES_ULISES.md`, verificado contra el código.

Convenciones: los comandos se corren **en el servidor**, parado en la carpeta del repo. Los
nombres de variables (`TELEGRAM_BOT_TOKEN`), comandos (`set_telegram_webhook`) y textos entre
comillas existen tal cual en el código. Las pantallas de Cloudflare, Google, Notion, Vapi y
Telegram **cambian seguido**: donde una etiqueta de la interfaz pueda haber cambiado, buscá
el equivalente; los nombres de variables y comandos de Jarvis, en cambio, son fijos.

- [1. Elegir y preparar el servidor](#1-elegir-y-preparar-el-servidor)
- [2. Fase A: anda en local, sin ninguna clave](#2-fase-a-anda-en-local-sin-ninguna-clave)
- [3. Claves y servicios, de lo más simple a lo más complejo](#3-claves-y-servicios-de-lo-más-simple-a-lo-más-complejo)
- [4. Primeras pruebas reales](#4-primeras-pruebas-reales)
- [5. Opcional: voz local](#5-opcional-voz-local)
- [6. Backups, restauración y mudanza](#6-backups-restauración-y-mudanza)

---

## 1. Elegir y preparar el servidor

Jarvis corre en un **VPS pago** (servidor Linux alquilado), decisión del 2026-10-14. Todavía
falta contratarlo. Jarvis **no necesita abrir puertos**: el túnel de Cloudflare sale desde el
servidor hacia afuera, y `web` solo escucha en `127.0.0.1`. El VPS sí tiene IP pública fija,
útil para restringir la clave de Google Places.

### 1.1 Requisitos mínimos

Las cifras de RAM y disco son **estimaciones** (no se midieron en un servidor real: todo se
probó en la máquina de desarrollo). Sirven para descartar hardware, no como garantía.

| | Stack por defecto (sin voz local) | Con voz local (`--profile voice`) |
| --- | --- | --- |
| Qué corre | `web` (gunicorn, 2 procesos), `worker` (Celery, 2 procesos), `beat`, `postgres`, `redis`, `builder` (Node, casi siempre inactivo) y, con túnel, `cloudflared` | Lo anterior + `stt` (Whisper) + `tts` (Piper) |
| CPU | 2 núcleos alcanzan | 4 núcleos recomendable: Whisper corre en CPU (`WHISPER_DEVICE=cpu`, `int8`) |
| RAM | 2 GB mínimo razonable (4 GB cómodo). El pico es armar una landing (`/armar landing`: `npm ci` + build de Next.js) | +1 a 2 GB extra para `stt`/`tts` |
| Disco | 20 GB libres como mínimo (imágenes Docker, base, `builds/`) | +~1 GB (modelos: ~500 MB de Whisper y ~110 MB de Piper según `PENDIENTES_ULISES.md`, más las imágenes) |
| Red | Salida a internet (Telegram, Anthropic, Google, Notion, Vapi, Cloudflare, `npm`) | Igual, más la descarga inicial de modelos |
| Otros | Docker Engine + plugin Compose **2.20 o más nuevo** (el `docker-compose.yml` usa `include:`) | Igual |

La voz local está **apagada por defecto** y hoy no le sirve a nada del bot (ver
[sección 5](#5-opcional-voz-local)). Elegí el servidor pensando en el stack por defecto.

### 1.2 El VPS elegido

> **Actualización 2026-10-21:** el servidor elegido es una máquina **gratis de Oracle Cloud**
> (Ampere A1, ARM, Always Free). El paso a paso completo está en [05 — Oracle Cloud](05-oracle-cloud.md);
> lo que sigue en esta sección queda como referencia si algún día se cambia a un VPS pago.

Se descartó la PC vieja de la abuela: depende de la luz y del internet de una casa, y el
disco viejo es el punto débil (`postgres` y las compilaciones escriben mucho). Un VPS está en
un datacenter (casi siempre arriba, para que el brief de las 07:30 llegue), no te obliga a
ocuparte del hardware y trae IP pública fija. A cambio, tus leads y notas quedan en un tercero
(las claves están en `.env`) y el costo es fijo todos los meses, **fuera de `core.costs`**: el
tope de USD 10/mes cubre solo las APIs.

El proveedor todavía no está elegido. Referencias de precio (**verificalas antes de comprar**,
cambian seguido):

| Opción | Recursos | Precio aproximado |
| --- | --- | --- |
| Hetzner Cloud CX23 (referencia) | 2 vCPU, 4 GB RAM, 40 GB NVMe | ~EUR 5,49/mes tras el aumento de junio de 2026 (~USD 6-7) |
| Contabo Cloud VPS S | 8 GB RAM | ~USD 7/mes |
| DigitalOcean / Vultr de 4 GB | 4 GB RAM | ~USD 24/mes (descartados por caros) |

Recomendación: 4 GB de RAM (cómodo para armar landings) y 20 GB de disco o más. Presupuesto
total proyectado: APIs ~USD 2 + VPS ~USD 6-7 = ~USD 8-9/mes (peor caso, con las APIs al tope:
~USD 16-17/mes). La voz local sigue apagada: un VPS de 4 GB queda justo para Whisper/Piper.
Como todo se mueve con un `pg_dump` y el `.env`, cambiar de proveedor después **no es
irreversible** (sección 6).

### 1.3 Sistema base

Cualquier Linux con Docker sirve. Al contratar el VPS, elegí la imagen Ubuntu 24.04 LTS (o
Debian 12), sugerencia y no requisito del proyecto. El VPS clona el código desde git (el repo
guarda LF, así que el problema de CRLF de Windows solo afecta al Docker local de desarrollo).

1. Instalá Docker Engine y el plugin Compose siguiendo la guía oficial de tu distribución
   (https://docs.docker.com/engine/install/). Después:
   ```bash
   sudo systemctl enable --now docker
   sudo usermod -aG docker $USER      # cerrá sesión y volvé a entrar
   docker --version
   docker compose version             # tiene que ser 2.20 o más nuevo
   ```
2. Instalá `git` y `curl` si no están.
3. **Rotación de logs de Docker** (evita que los logs llenen el disco). Crear
   `/etc/docker/daemon.json` con:
   ```json
   { "log-driver": "json-file", "log-opts": { "max-size": "10m", "max-file": "3" } }
   ```
   y `sudo systemctl restart docker`. Solo afecta a contenedores creados después: hacelo
   antes del primer `docker compose up`.
4. Firewall: no hace falta abrir nada más que SSH. `web` publica solo en `127.0.0.1`,
   Postgres y Redis no publican puertos.
5. Los contenedores tienen `restart: unless-stopped`: vuelven solos después de reiniciar el
   servidor si Docker arranca con el sistema (paso 1). La zona horaria del servidor da igual:
   los horarios de Jarvis van fijos en hora de Córdoba (`CELERY_TIMEZONE`).

### 1.4 Traer el código

El código integrado vive en la rama **`integracion`** (`main` solo tiene el commit de
arranque). Hasta que decidas mergear, cloná esa rama:

```bash
git clone -b integracion https://github.com/ulisao/jarvis-estudio.git
cd jarvis-estudio
```

Si el repo es privado necesitás autenticarte (token personal de GitHub o una *deploy key*
SSH). Sin GitHub: copiá la carpeta con `rsync -a --exclude .git ./jarvis-estudio/ usuario@servidor:jarvis-estudio/`,
pero perdés el `git pull` para actualizar (ver [03 — Uso, sección "Actualizar el código"](03-uso.md#actualizar-el-código)).
Estas guías están en la rama `docs/guia-usuario` hasta que la mergees.

---

## 2. Fase A: anda en local, sin ninguna clave

Objetivo: los seis contenedores arriba, el admin accesible y los tests en verde. **Ninguna
clave externa hace falta.**

### 2.1 El `.env`

```bash
cp .env.example .env
chmod 600 .env
```

Editá `.env` y completá **estas tres cosas** (el resto queda vacío por ahora):

| Variable | Valor | Por qué |
| --- | --- | --- |
| `DJANGO_SETTINGS_MODULE` | `core.settings.prod` | El default de compose es `dev` (`DEBUG`, clave de desarrollo, `ALLOWED_HOSTS="*"`). `prod` exige clave propia y activa cookies `Secure`. |
| `DJANGO_SECRET_KEY` | un valor largo al azar | En `prod` es obligatoria: sin ella el proceso muere con `DJANGO_SECRET_KEY es obligatorio en producción`. El token de Google Calendar se cifra con `GOOGLE_TOKEN_KEY`, que en `prod` es obligatoria si cargás `GOOGLE_OAUTH_CLIENT_ID`. |
| `POSTGRES_PASSWORD` | una contraseña propia | El default es `jarvis`. |

Generá los valores con:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(50))"   # DJANGO_SECRET_KEY
python3 -c "import secrets; print(secrets.token_hex(24))"       # POSTGRES_PASSWORD
```

Dejá `DJANGO_DEBUG=` vacío (vale `False`). Usá esos generadores y no
`get_random_secret_key()` de Django (que sugiere `PENDIENTES_ULISES.md`): ese puede producir
`$`, `#` o `%`, que Compose y `django-environ` interpretan. Para la contraseña de Postgres
usá solo letras y números (`token_hex`): va dentro de una URL (`DATABASE_URL`) y un carácter
especial la rompería.

> **Cuidado: la contraseña de Postgres se fija la PRIMERA vez que se crea el volumen
> `pgdata`.** Si levantás una vez con `jarvis` y después cambiás `POSTGRES_PASSWORD`, la base
> sigue con la vieja y `web`/`worker` no pueden conectarse. Definila **antes del primer
> `docker compose up`**. Si ya te pasó, ver
> [04 — Troubleshooting](04-troubleshooting.md#postgres-la-contraseña-no-coincide).

Otras variables de la Fase A (ya tienen defaults razonables): `DJANGO_ALLOWED_HOSTS`
(`localhost,127.0.0.1`), `WEB_PORT` (8000). `PUBLIC_BASE_URL` se completa en el paso del túnel;
su host se agrega solo a `ALLOWED_HOSTS` y `CSRF_TRUSTED_ORIGINS`.

### 2.2 Construir y levantar

```bash
docker compose build          # la primera vez tarda varios minutos (necesita internet)
docker compose up -d
docker compose ps
```

`docker compose ps` tiene que mostrar seis servicios: `postgres` y `redis` en `healthy`,
y `web`, `worker`, `beat` y `builder` en `running`/`up`. **No** aparecen `cloudflared`
(profile `tunnel`) ni `stt`/`tts` (profile `voice`): es lo esperado. Sin `.env` también
funcionaría, con las contraseñas por defecto.

Al arrancar, `web` corre `python manage.py migrate --noinput` y después `gunicorn`. Esperá
unos segundos y verificá:

```bash
curl -i http://127.0.0.1:8000/healthz
# HTTP/1.1 200 OK ... {"status": "ok"}
```

Si no responde: `docker compose logs -f web` (ver [04 — Troubleshooting](04-troubleshooting.md#contenedores-que-no-arrancan)).

### 2.3 Superusuario y admin

Después de que `/healthz` conteste (o sea, cuando ya migró la base):

```bash
docker compose run --rm web python manage.py createsuperuser
```

El admin escucha en `127.0.0.1:8000` **del servidor**, no de tu compu. Para abrirlo desde tu
compu, hacé un túnel SSH y usá el navegador local:

```bash
ssh -L 8000:127.0.0.1:8000 usuario@servidor
# después, en tu navegador: http://127.0.0.1:8000/admin/
```

Con `core.settings.prod` las cookies de sesión y CSRF son `Secure`; en `http://127.0.0.1` los
navegadores modernos suelen aceptarlas, pero **no está verificado**. Si el login falla o
vuelve a la pantalla de login, ver [04 — Troubleshooting](04-troubleshooting.md#el-admin-no-deja-iniciar-sesión).

Qué tenés que ver ya en el admin: **Leads** vacío, **búsquedas (Places)** con 48 filas (6
localidades × 8 rubros, sembradas por una migración), **fuentes de Notion** con 5 filas
(Académico, Compromisos y agenda, Trabajo, Rutina y hábitos, Ideas; sin id, inactivas) y
**gastos de API** vacío. Es un buen chequeo de que las migraciones corrieron.

### 2.4 Tests

```bash
docker compose run --rm --no-deps web pytest
```

Usa `core.settings.test` (SQLite en memoria, sin Postgres ni Redis, todo mockeado). Tiene que
terminar en verde; no llama a ningún servicio real ni gasta plata.

**Fase A lista.** Hasta acá Jarvis corre pero no habla con ningún servicio externo: cada
función que necesite una clave te avisa que falta (por ejemplo `falta GOOGLE_PLACES_KEY en .env`).

---

## 3. Claves y servicios, de lo más simple a lo más complejo

### 3.0 Orden y por qué

| # | Servicio | Depende de | Para qué |
| --- | --- | --- | --- |
| 1 | Telegram | nada | Poder recibir avisos; sin túnel todavía no contesta comandos |
| 2 | Túnel de Cloudflare | Telegram (para registrar el webhook) | URL pública https: obligatoria para el webhook de Telegram y para Vapi |
| 3 | Anthropic | nada | Puntuar leads, resumen del brief, lenguaje natural, `/armar` |
| 4 | Notion | Anthropic (solo para probar el texto libre) | Agenda del brief y destino de recordatorios/ideas |
| 5 | Google Calendar | proyecto de Google Cloud | Eventos de "Hoy" y agenda de callbacks de la voz |
| 6 | Google Places | proyecto de Google Cloud (+ facturación) | Encontrar comercios (los leads) |
| 7 | Cloudflare Pages | Anthropic, un lead | Preview de las landings de `/armar` |
| 8 | Vapi + widget | túnel, `PUBLIC_BASE_URL`, (idealmente Calendar) | Voz para clientes en la web |

Por qué así: el orden que sugería `PENDIENTES_ULISES.md` (túnel antes de Telegram) no se puede
seguir al pie de la letra, porque `set_telegram_webhook` exige que `PUBLIC_BASE_URL` sea
`https://` (si no, dice `PUBLIC_BASE_URL tiene que ser https://`). Por eso: primero creás el bot
y cargás sus datos (paso 1), después el túnel y ahí registrás el webhook (paso 2). Places y
Calendar comparten proyecto de Google Cloud: creálo una vez. El resto es de menor a mayor
esfuerzo (Vapi es el último porque necesita todo lo anterior).

**Cómo aplicar un cambio en `.env`.** Después de editar el archivo:

```bash
docker compose up -d
```

Recrea los contenedores cuyo entorno cambió. `docker compose restart` **no** relee el `.env`.
Si dudás de que tomó la variable: `docker compose up -d --force-recreate web worker beat`.
Los `docker compose run --rm web ...` sí leen el `.env` actual en cada corrida.

### 3.1 Telegram: crear el bot y tus datos

- **Por qué:** toda la interacción diaria es por Telegram.
- **Variables:** `TELEGRAM_BOT_TOKEN`, `TELEGRAM_OWNER_CHAT_ID`, `TELEGRAM_WEBHOOK_SECRET`.

1. En Telegram hablá con **@BotFather** → `/newbot` → nombre y usuario (tiene que terminar
   en `bot`) → copiá el token a `TELEGRAM_BOT_TOKEN=` en `.env`.
2. Mandale `/start` a tu bot nuevo (todavía no va a contestar: es normal). Después abrí en el
   navegador `https://api.telegram.org/bot<TOKEN>/getUpdates` y copiá `message.chat.id` a
   `TELEGRAM_OWNER_CHAT_ID=`. Alternativa: preguntárselo a @userinfobot. **Hacelo antes de
   registrar el webhook**: con un webhook activo, `getUpdates` deja de devolver mensajes.
3. Generá el secreto del webhook (tiene que tener 16–256 caracteres de `A-Z a-z 0-9 _ -`):
   ```bash
   python3 -c "import secrets; print(secrets.token_urlsafe(32))"
   ```
   y guardalo en `TELEGRAM_WEBHOOK_SECRET=`.
4. Aplicá: `docker compose up -d`.

**Cómo saber que anduvo:** aunque todavía no haya túnel, Jarvis ya puede *mandarte* mensajes
(es tráfico saliente):

```bash
docker compose run --rm web python manage.py shell -c "from core.contracts.registry import get_notifier; print(get_notifier().send('hola desde Jarvis'))"
```

Te tiene que llegar "hola desde Jarvis" al chat con tu bot. Si dice `falta TELEGRAM_BOT_TOKEN`
o `falta TELEGRAM_OWNER_CHAT_ID`, revisá el `.env`.

### 3.2 Túnel de Cloudflare y webhook de Telegram

- **Por qué:** Telegram (webhook) y Vapi necesitan una URL https pública que llegue a tu
  servidor; el túnel la da sin abrir puertos.
- **Requisitos:** una cuenta de Cloudflare y un dominio administrado ahí (para armar
  `jarvis.<tu-dominio>`; confirmalo en el dashboard).
- **Variables:** `CLOUDFLARE_TUNNEL_TOKEN`, `PUBLIC_BASE_URL`.

1. Cloudflare → Zero Trust → Networks → Tunnels → Create tunnel → tipo Cloudflared → nombre
   `jarvis`. Copiá el token (lo que sigue a `--token` en el comando que muestra la pantalla).
2. En *Public Hostnames* agregá **tres** entradas para `jarvis.<tu-dominio>`, todas con
   servicio `HTTP` → `web:8000`, con estos paths:
   - `^/healthz$`
   - `^/tg/.*`
   - `^/voice/.*`

   **No publiques `/admin`** ni un hostname sin path. (Si algún día querés el admin desde
   afuera: hostname aparte protegido con Cloudflare Access y ese hostname en `ADMIN_HOSTS`.)
3. En `.env`:
   ```
   CLOUDFLARE_TUNNEL_TOKEN=<el token>
   PUBLIC_BASE_URL=https://jarvis.<tu-dominio>
   ```
4. Levantá con el profile del túnel:
   ```bash
   docker compose --profile tunnel up -d
   ```
   Tip: para no repetir `--profile tunnel` en cada comando, agregá `COMPOSE_PROFILES=tunnel` al
   `.env` (variable estándar de Compose). Si más adelante activás la voz local:
   `COMPOSE_PROFILES=tunnel,voice`.
5. **Desde afuera de tu red** (por ejemplo, con los datos del celular):
   ```bash
   curl -i https://jarvis.<tu-dominio>/healthz    # 200 {"status": "ok"}
   curl -i https://jarvis.<tu-dominio>/admin/     # 404 (a propósito)
   ```
6. Registrá el webhook de Telegram:
   ```bash
   docker compose run --rm web python manage.py set_telegram_webhook --drop-pending
   ```
   Tiene que decir `Webhook registrado en https://jarvis.<tu-dominio>/tg/xxxx…` (solo muestra 4
   caracteres del secreto).

**Cómo saber que anduvo:** desde tu cuenta mandale `/start` al bot:
`Hola Ulises, Jarvis está en línea. /help para ver comandos.` Probá `/help`, `/gasto` y
`/pendientes` (con la base vacía dice `No tenés leads para contactar 🎉`). Desde **otra**
cuenta de Telegram el bot no debe contestar nada (silencio a propósito).

Si cambiás el dominio o el secreto más adelante, volvé a correr `set_telegram_webhook`. Para
rotar el token del túnel: Cloudflare → tu túnel → *Refresh token* → nuevo valor en `.env` →
`docker compose --profile tunnel up -d cloudflared` → verificá `/healthz` desde afuera →
revocá el token viejo si corresponde.

### 3.3 Anthropic (Claude)

- **Por qué:** puntúa leads (Haiku, Batch API), redacta el resumen del brief, entiende los
  mensajes libres y genera el contenido de `/armar` (Sonnet). Es el gasto principal.
- **Variable:** `ANTHROPIC_API_KEY`.

1. https://console.anthropic.com → Settings → API Keys → Create Key (nombre `jarvis`) →
   `ANTHROPIC_API_KEY=sk-ant-...` en `.env`.
2. Settings → Limits → **Spend limit: USD 10/mes** (y, si te deja, una alerta por mail en USD
   8). Es la red de seguridad de afuera; el guard de Jarvis (`core.costs`) es la de adentro.
3. Comprobá los precios: `apps/llm/pricing.py` tiene `PRICES` (hoy Haiku 1/5 y Sonnet 2/10 USD
   por millón de tokens de entrada/salida) y nadie los verificó contra la tabla oficial
   (https://www.anthropic.com/pricing), sobre todo Sonnet 5. Si difieren, corregí ese archivo
   (es el único lugar) y reiniciá (`docker compose restart web worker beat`).
4. Aplicá: `docker compose up -d`.

**Cómo saber que anduvo:**

```bash
docker compose run --rm web python manage.py shell -c "from core.contracts.registry import get_llm_client as g; print(g().complete('Decí hola'))"
```

Responde un saludo y aparece una fila en el admin, sección **gastos de API**
(`/admin/costs/apicost/`). También `/gasto` en Telegram muestra el gasto de Anthropic. Ahora
un texto libre al bot (por ejemplo `¿qué tengo hoy?`) debería contestar.

### 3.4 Notion

- **Por qué:** el brief lee tu agenda de Notion, y los recordatorios e ideas que le dictás al
  bot se **crean** ahí (Jarvis nunca edita ni borra en Notion).
- **Variable:** `NOTION_TOKEN`. Los ids de las bases se cargan en el admin, no en `.env`.

1. https://www.notion.so/my-integrations → New integration → tipo **Internal**, nombre
   `Jarvis`, en el workspace donde vive "Mi Vida - Jarvis". Capabilities: **Read content** e
   **Insert content** (sin Update). Sin acceso a emails.
2. Copiá el *Internal Integration Secret* a `NOTION_TOKEN=` en `.env` y `docker compose up -d`.
3. En Notion, abrí la página "Mi Vida - Jarvis" → `···` → Connections → *Connect to* →
   `Jarvis`. (Compartí también la base **Ideas** si vive fuera de esa página.)
4. Para cada base (Académico, Compromisos y agenda, Trabajo, Rutina y hábitos): abrila como
   página completa → *Copy link* → pegá el link entero en `database_id` en
   `/admin/personal/notionsource/` (sección **fuentes de Notion**; se guarda solo el id de 32
   caracteres).
5. Revisá los nombres de propiedad de cada fuente (`prop_titulo`, `prop_fecha`, `prop_estado`)
   y `estados_hechos` (qué valores cuentan como terminado) y marcá `activo` en las que quieras
   leer. Si el nombre de la propiedad de fecha no coincide con el de tu base, Notion contesta
   400, se loguea el error y esa base aparece **vacía** en el brief (ver
   [04](04-troubleshooting.md#notion-devuelve-vacío-o-no-lee-una-base)).
6. **Ideas** (escritura): pegá también el id o el link de la base Ideas en el mismo admin. Alcanza
   con el id; puede quedar inactiva (solo se escribe). Si Ideas no tiene propiedad "Fecha",
   dejala **inactiva** para que no falle la lectura del brief.
   **Compromisos y agenda** y **Académico** también son escribibles con el id del paso 4. Los
   recordatorios que dictás por Telegram caen en **Compromisos y agenda** (no en Académico).

La caché de Notion dura 10 minutos; guardar una fuente en el admin la vacía (o usá la acción
"Vaciar la caché de Notion").

**Cómo saber que anduvo:**

```bash
docker compose run --rm web python manage.py shell -c "from core.contracts.registry import get_personal_context as g; print(g().today_items(), g().week_deadlines())"
```

Muestra tus ítems (dos listas; vacías si no tenés nada con fecha en esa ventana). Para la
escritura, mandale al bot `recordame probar Jarvis mañana` (necesita Anthropic): responde
`⏰ Anotado en Compromisos y agenda: «...»` y aparece la página en Notion.

### 3.5 Google Calendar (OAuth)

- **Por qué:** los eventos de hoy aparecen en el brief, y cuando alguien agenda una llamada
  desde el widget se crea el evento "Llamar a ...". Sin esto la voz solo ofrece la franja
  lun–vie 18–21 y no crea eventos.
- **Variables:** `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` y, opcionales,
  `GOOGLE_CALENDAR_ID` (`primary`), `GOOGLE_TOKEN_KEY`, `CALENDAR_SLOTS` (`1-5 18:00-21:00`).

1. https://console.cloud.google.com → creá (o reusá) un proyecto, por ejemplo
   `jarvis-estudio`. **APIs y servicios → Biblioteca → Google Calendar API → Habilitar.**
2. *OAuth consent screen* (pantalla de consentimiento): tipo **External**, nombre `Jarvis`;
   scopes `.../auth/calendar.events` y `.../auth/calendar.freebusy`; agregá tu cuenta como
   *test user*.
   **Ojo con los 7 días:** mientras la app esté en modo **Testing**, el refresh token vence a
   los 7 días y vas a tener que reautorizar cada semana. Para evitarlo pasala a **In
   production** sin verificar (es uso propio; Google muestra una advertencia al aceptar).
3. Credenciales → Crear credenciales → ID de cliente de OAuth → tipo **Desktop app** →
   copiá el id y el secreto a `.env` (`GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`).
   Recomendado: definí `GOOGLE_TOKEN_KEY` con un valor fijo al azar; así podés rotar
   `DJANGO_SECRET_KEY` sin reautorizar (el token se guarda cifrado con esa clave).
4. `docker compose up -d`.
5. Autorizá (flujo copiar/pegar, no hace falta navegador en el servidor):
   ```bash
   docker compose run --rm web python manage.py google_calendar_auth
   ```
   Imprime una URL: abrila en cualquier navegador, con tu cuenta de Google, y aceptá. Google te
   redirige a `http://127.0.0.1:8765/?code=...`; **la página no carga y está bien**. Copiá la
   URL completa de la barra de direcciones y corré:
   ```bash
   docker compose run --rm web python manage.py google_calendar_auth --code '<URL copiada>'
   ```
   (con comillas simples, la URL tiene `&`). Tiene que decir `Listo: Google Calendar autorizado
   (refresh token guardado cifrado). Probalo con --check.`
   Hacelo dentro de los 15 minutos de haber sacado la URL (el pedido guarda un `state` y la
   clave de PKCE en Redis); si se pasa, volvé a correr el comando sin `--code`.

**Cómo saber que anduvo:**

```bash
docker compose run --rm web python manage.py google_calendar_auth --check
```

`OK: calendario 'primary' responde; N bloque(s) ocupado(s) en las próximas 24 h.` Los eventos
de hoy salen en la sección "Hoy" del brief. Si vuelve a fallar con `invalid_grant`, ver
[04](04-troubleshooting.md#google-calendar-invalid_grant-o-no-devolvió-refresh_token).

### 3.6 Google Places (facturación y cuotas)

- **Por qué:** es la fuente de los leads (busca comercios por rubro y localidad).
- **Variable:** `GOOGLE_PLACES_KEY` (opcionales: `PLACES_MONTHLY_REQUEST_LIMIT`=900,
  `PLACES_MAX_PAGES`=1).

1. En el mismo proyecto de Google Cloud, **vinculá una cuenta de facturación** (Places la exige
   aunque quedes en el tier gratis).
2. APIs y servicios → Biblioteca → habilitá **Places API (New)** (no la vieja).
3. Credenciales → Crear clave de API → editarla: *Restricciones de API* = solo Places API
   (New); *Restricciones de aplicación* = la IP pública del servidor (o *Ninguna* si cambia).
4. `GOOGLE_PLACES_KEY=...` en `.env` y `docker compose up -d`.
5. Facturación → Presupuestos y alertas: un presupuesto de USD 5 con alertas al 50/90/100 %.
6. Places API (New) → Cuotas: poné un tope diario de Text Search y de Place Details (60/día
   cada una era lo sugerido en `PENDIENTES_ULISES.md`) como segunda red por si falla el
   contador local. La corrida semanal hace hasta 48 búsquedas (una por combinación
   activa) en un día: 60 alcanza; el refresco de leads viejos usa Place Details y podría
   toparse con un tope diario bajo (queda en el resumen como error). Los precios de Google
   cambian: verificá en su página de precios cuánto cuesta cada SKU.

El contador propio de Jarvis corta en `PLACES_MONTHLY_REQUEST_LIMIT` (900) requests por mes,
por debajo del gratis de Google según el comentario del código; el guard de presupuesto
(`core.costs`) además apaga Places al llegar a USD 9 de gasto total.

**Cómo saber que anduvo:**

```bash
docker compose run --rm web python manage.py shell -c "from apps.leads import places; print(places.search('ferretería','Marcos Juárez, Córdoba')[:2])"
```

Devuelve comercios reales. Gasta 1 request del contador.

**Primer flujo completo (ya con Places + Anthropic + Telegram):**

1. En Telegram: `/buscar ahora` → "✅ Sí, buscar". Corre la prospección (hasta 48 búsquedas) y te
   manda un resumen `🔎 Prospección semanal ...`.
2. Los leads nuevos quedan en estado `nuevo`; la puntuación corre sola **domingos 04:00**. Para
   no esperar:
   ```bash
   docker compose run --rm web python manage.py shell -c "from apps.llm.tasks import score_pending; print(score_pending())"
   ```
   Imprime el `batch_id`. Es la Batch API de Anthropic: puede tardar desde minutos hasta horas
   (el código espera hasta 29 h); cada 30 minutos `collect_scores` cobra el batch y pasa los
   leads a `sugerido`.
3. Con leads `sugerido`, pedí un brief ya (no espera al lunes 07:30):
   ```bash
   docker compose exec web python manage.py shell -c "from apps.bot.tasks import daily_brief; daily_brief()"
   ```
   Te llega el brief con el top 3 y los botones Contactar / Descartar / En 7 días. Gasta una
   llamada corta a Haiku para el resumen.

### 3.7 Cloudflare Pages (para `/armar`)

- **Por qué:** `/armar landing` sube la landing como preview a Cloudflare Pages. (Bot de
  WhatsApp y recepcionista no suben nada.)
- **Variables:** `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`.

1. Cloudflare → My Profile → API Tokens → Create Token → *Custom*: permiso **Account →
   Cloudflare Pages → Edit**, limitado a la cuenta del estudio → copialo a
   `CLOUDFLARE_API_TOKEN=`. (Es un token distinto del del túnel.)
2. Workers & Pages → panel derecho → *Account ID* → `CLOUDFLARE_ACCOUNT_ID=`.
3. `docker compose up -d`. El servicio `builder` (Node) ya está corriendo desde la Fase A.
4. Necesitás además Anthropic y al menos un lead en el CRM.

**Cómo saber que anduvo:** en Telegram `/armar landing <nombre o id de un lead>` → "✅ Sí,
armar" (~USD 0,05). Tarda unos minutos la primera vez (`npm ci`; el tope es de 15 min).
Llega el link de preview y la lista de campos `[COMPLETAR]`. Verificá:

```bash
curl -sI https://<preview>.pages.dev | rg -i x-robots     # X-Robots-Tag: noindex
```

y que el proyecto `jv-...` aparezca en Workers & Pages. **Riesgo abierto:** la subida
directa (Direct Upload) nunca se probó contra Cloudflare real y `apps/factory/pages.py::asset_hash`
usa sha256 donde `wrangler` usa blake3. Si Cloudflare rechaza la subida, vas a ver
`No se pudo subir el preview a Cloudflare Pages: ...`
([04](04-troubleshooting.md#armar-falla)). Después de probar, borrá el proyecto de prueba o
esperá al borrado automático (a los 60 días).

Para ver el error crudo sin Telegram (útil para depurar):

```bash
docker compose run --rm web python manage.py shell -c "from apps.factory.builder import TemplateServiceBuilder as B; from core.contracts.types import ServiceKind as K; d=B().build(K.LANDING, <lead_id>); print(d.preview_url, d.campos_completar, d.error)"
```

### 3.8 Vapi (voz para clientes) y widget

- **Por qué:** el botón "Hablar con el asistente" en la web del estudio.
- **Variables:** `VAPI_PRIVATE_KEY`, `VAPI_PUBLIC_KEY`, `VAPI_WEBHOOK_SECRET`,
  `VOICE_WIDGET_ORIGINS`, `VOICE_WHATSAPP_URL` (y `VAPI_ASSISTANT_ID` solo si no corrés
  `sync_vapi_assistant` en este servidor).
- **Requisitos:** túnel funcionando y `PUBLIC_BASE_URL` https. Conviene tener Google Calendar
  (paso 3.5) antes de probar el agendado de llamadas.

1. dashboard.vapi.ai → Organization → API Keys: la clave **privada** a `VAPI_PRIVATE_KEY`, la
   **pública** a `VAPI_PUBLIC_KEY`.
2. Generá el secreto del webhook: `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`
   → `VAPI_WEBHOOK_SECRET`. (Sin él el webhook contesta 403 a todo.)
3. Si Vapi lo pide (para usar el modelo Claude): Provider Credentials → Anthropic, con una
   clave de Anthropic.
4. `docker compose up -d`.
5. Subí el asistente. Primero mirá qué mandaría (no hace requests):
   ```bash
   docker compose run --rm web python manage.py sync_vapi_assistant --dry-run
   ```
   y después de verificarlo, real:
   ```bash
   docker compose run --rm web python manage.py sync_vapi_assistant
   ```
   Tiene que decir `Asistente creado: Jarvis Estudio (<id>)`. Una segunda corrida dice `Sin
   cambios: Jarvis Estudio (<id>). Usá --force para subirlo igual.` Si Vapi contesta 400 el
   comando muestra `Vapi rechazó el sync: ...` con el campo; los nombres de campo dudosos (no
   verificados contra la API real) son `server.headers`, `artifactPlan.recordingEnabled`,
   `model.model` (puede pedir el id con fecha), `voice` (Azure `es-AR-ElenaNeural`) y
   `messagePlan`. Cada vez que cambies `apps/voice/assistant.json` o
   `apps/voice/prompts/assistant_system.md`, volvé a correr el comando.
6. En el dashboard de Vapi → Assistants → **Jarvis Estudio** deberías ver: primera frase,
   Haiku, Deepgram `es`, 300 s de duración máxima / 20 s de silencio, grabación activada,
   Server URL `https://jarvis.<dominio>/voice/webhook` y las 3 tools.
7. Chequeá el estado público:
   ```bash
   curl https://jarvis.<tu-dominio>/voice/status
   ```
   Tiene que decir `"enabled": true`. Si dice `"reason": "sin_configurar"` falta
   `VAPI_PUBLIC_KEY` o correr el sync; `"presupuesto"` = voz cortada por gasto.
8. **El widget:**
   1. Abrí `https://cdn.jsdelivr.net/npm/@vapi-ai/web@2.3.8/+esm` en el navegador: tiene que
      devolver JavaScript. Si no, cambiá `SDK_VERSION` en `web_widget/jarvis-voice.js` por la
      última 2.x de npm.
   2. En `.env`: `VOICE_WIDGET_ORIGINS=https://www.<estudio>.com,https://<estudio>.com`
      (**origen**: esquema + dominio, sin path ni `/` final; ponés los dos si la web responde con
      y sin `www`) y `VOICE_WHATSAPP_URL=https://wa.me/549XXXXXXXXXX`. `docker compose up -d`.
   3. Prueba desde el celular con datos móviles (el micrófono solo anda en https):
      `https://jarvis.<tu-dominio>/voice/widget/demo.html` → tocar el botón, aceptar el
      micrófono, pedir "que me llamen" y "hablar ahora", y cortar.
   4. Recién cuando ande, en la web del estudio, antes de `</body>`:
      ```html
      <script src="https://jarvis.<tu-dominio>/voice/widget/jarvis-voice.js"
              data-status-url="https://jarvis.<tu-dominio>/voice/status" defer></script>
      ```

**Cómo saber que anduvo:** en el dashboard de Vapi (Call Logs) aparece la llamada con las tools
respondiendo; en Telegram llega `🔴 Quiere hablar ahora: ...` (con sonido) y, al cortar,
`📞 Llamada terminada — ...`; en el admin aparecen la **llamada** (`/admin/voice/call/`) y el
lead. Cada llamada se estima en USD 0,60 para dejarla entrar y el máximo es de 5 minutos.

---

## 4. Primeras pruebas reales

Son las "partes humanas" que los agentes no pueden hacer solos. Anotá los resultados (por
ejemplo en `PROGRESS.md` o donde prefieras).

### 4.1 Corrida mínima de prospección (opcional, gasta centavos)

Mide el costo real de una búsqueda y un batch con tus claves. Hace falta `GOOGLE_PLACES_KEY` y
`ANTHROPIC_API_KEY` (Telegram opcional):

```bash
docker compose up -d postgres redis
docker compose run --rm web python manage.py migrate
docker compose run --rm -T -e SMOKE_RUBRO="ferretería" -e SMOKE_LOCALIDAD="Marcos Juárez, Córdoba" web python manage.py shell < tests/e2e/smoke_fase1.py
```

(agregá `-e SMOKE_TELEGRAM=1` para recibir el brief). Espera el batch hasta 90 minutos e imprime
scores, filas de gasto y `TOTAL corrida: USD ...`.

### 4.2 Tres `/armar` con leads reales

Uno de cada tipo, con un lead real cada uno:

1. `/armar landing <lead>`: abre el preview; revisá el texto, que **no haya datos inventados**
   (lo dudoso debe venir como `[COMPLETAR]`) y que el preview tenga `noindex`.
2. `/armar bot <lead>`: revisá el JSON (flujo de n8n) que queda en `builds/` (ver
   [03 — Uso](03-uso.md#armar-de-punta-a-punta)).
3. `/armar recepcionista <lead>`: igual, el JSON del asistente de Vapi del cliente.

Anotá cuánto costó cada uno (`/gasto`) y cuántos `[COMPLETAR]` tuviste que resolver a mano.
Opcional: probar el flujo del bot en tu n8n (en tu **PC**, porque el servidor no tiene Node
fuera del contenedor `builder`): `npm ci --prefix templates_repo/bot_whatsapp && npm run
render --prefix templates_repo/bot_whatsapp`, importar `templates_repo/bot_whatsapp/dist/flow.json`
en n8n y seguir `templates_repo/bot_whatsapp/README.md` para conectarlo a un cliente real.

### 4.3 Diez mensajes de texto libre

Criterio pendiente: **al menos 8 de 10 bien clasificados**. Mandá diez mensajes reales y
anotá si la intención fue correcta. Un set de ejemplo:

| # | Mensaje | Debería ser |
| --- | --- | --- |
| 1 | `recordame entregar el TP de Sistemas el jueves` | recordatorio → Compromisos y agenda |
| 2 | `anotá que mañana a las 15 llamo al contador` | recordatorio con hora |
| 3 | `idea: un bot que avise vencimientos de monotributo` | idea → Ideas |
| 4 | `idea para el estudio: plantilla de landing para gimnasios` | idea |
| 5 | `hablé con la ferretería López, quiere web` | nota_lead |
| 6 | `nota sobre la panadería del centro: pidió presupuesto` | nota_lead |
| 7 | `¿qué tengo hoy?` | pregunta |
| 8 | `¿qué vence esta semana?` | pregunta |
| 9 | `¿tengo llamadas para devolver?` | pregunta |
| 10 | `gracias` | otro (responde la ayuda) |

Recordá que un audio o nota de voz recibe `🔇 La voz está desactivada por ahora...`: solo texto.
Y que "TP" va a **Compromisos y agenda**, no a Académico (es una decisión conocida).

### 4.4 Una semana de briefs

Durante cinco días hábiles seguidos comprobá que el brief llega **a las 07:30** (lunes a
viernes), que cada sección tiene sentido (Hoy, Esta semana, Top leads, Para devolver), que no
aparece ningún `⚠️ No pude leer ...` y que la última línea de gasto crece razonablemente.
Mirá `/gasto` al final de la semana: la proyección para el mes tiene que quedar bajo USD 10.

### 4.5 Las 20 llamadas de prueba de voz

Criterio de corte de la fase de voz: latencia, comprensión del acento y **menos de USD 0,15 por
minuto**. Con el widget andando, hacé 20 llamadas de amigos/familia desde
`https://jarvis.<dominio>/voice/widget/demo.html` (algunas "hablar ahora", otras agendar,
alguna que corte), completá después de cada una `tests/e2e/planilla_llamadas_fase2.csv` y al
final:

```bash
docker compose exec -T -e RESUMEN_N=20 web python manage.py shell < tests/e2e/resumen_llamadas.py
```

Si latencia y comprensión son aceptables y el costo por minuto queda bajo USD 0,15, el botón
queda; si no, apagalo sacando el `<script>` de la web.

### 4.6 Checklist legal manual

El documento de origen ("Jarvis del Estudio", sección Legal) no está en el repo: esto es lo que
el código y las decisiones dejan como parte humana. No es asesoramiento legal.

- [ ] **Ley 26.951 (Registro Nacional "No Llame")**: Jarvis nunca contacta a nadie solo (el botón
      "Contactar" solo cambia el estado del lead). Antes de **llamar o escribir vos** a un
      comercio o persona, verificá que no figure en el registro.
- [ ] **Términos de Google Places / Maps Platform**: leé los términos vigentes sobre qué datos
      podés guardar, por cuánto tiempo y cómo usarlos. El código guarda el `place_id` y borra los
      datos de un lugar que Google ya no conoce (respuesta 404), pero el resto de las condiciones
      las tenés que revisar vos.
- [ ] **Aviso de grabación en la web del estudio**: el asistente empieza diciendo "Esta
      conversación puede quedar grabada" y el widget muestra "Asistente automático · la
      conversación puede quedar grabada", pero la web debería tener además su texto de
      privacidad. Las transcripciones y grabaciones se borran a los 30 días (tarea
      `purge_transcripts`, diaria 03:30).
- [ ] **Las plantillas que entregás a un cliente** (bot de WhatsApp): usar solo la API oficial de
      WhatsApp del cliente (lo dice `templates_repo/bot_whatsapp/README.md`).

---

## 5. Opcional: voz local

`stt` (Whisper) y `tts` (Piper) están **apagados por defecto** (profile `voice`). Encenderlos
hoy **no cambia nada del bot**: el lenguaje natural es solo texto y un audio recibe `La voz está
desactivada por ahora`; ninguna parte del bot llama a `transcribe`/`speak`. Sirve para
probar la voz local (el código se conservó para reactivarla más adelante). No lo confundas con la
voz de **Vapi** (el widget), que es otra cosa y no depende de estos servicios.

```bash
docker compose --profile voice up -d --build stt tts    # baja ~500 MB de Whisper y ~110 MB de Piper la primera vez
docker compose ps                                        # esperar 'healthy' (hasta unos 10 minutos la primera vez)
docker compose run --rm web python manage.py voice_selftest
```

El selftest genera un audio con Piper, lo transcribe con Whisper y mide el tiempo. Termina en
`OK: ratio ...` si transcribe 30 s de audio en menos de 15 s. Si dice `LENTO: ...`, poné
`WHISPER_MODEL=base` en `.env` (el default es `small`) y `docker compose --profile voice up -d stt`.
Otras variables opcionales: `WHISPER_LANGUAGE`, `WHISPER_DEVICE`, `WHISPER_COMPUTE_TYPE`,
`WHISPER_BEAM_SIZE`, `WHISPER_CPU_THREADS`, `PIPER_VOICE`, `TTS_OPUS_BITRATE`. Para apagarlos:
`docker compose --profile voice stop stt tts`.

---

## 6. Backups, restauración y mudanza

### 6.1 Qué hay que respaldar

| Qué | Dónde está | Cómo |
| --- | --- | --- |
| Leads, historial, llamadas, entregables, fuentes de Notion, gastos, credencial de Google | Postgres (volumen `pgdata`) | `pg_dump` (abajo) |
| Claves y configuración | `.env` | Copia aparte y **cifrada** (tiene todas las claves). Sin `DJANGO_SECRET_KEY` / `GOOGLE_TOKEN_KEY` iguales no se descifra el token de Google |
| Builds de `/armar` | carpeta `builds/` del repo | Solo si te importan (los previews de landing viven en Cloudflare, 60 días) |
| Agenda, ideas, recordatorios, audio de llamadas | Notion, Google Calendar, Vapi | Están afuera: no los replica Jarvis |

Redis (colas y caché) no hace falta respaldarlo.

### 6.2 Backup de la base

Lo hace `scripts/backup.sh`: `pg_dump` comprimido, con `set -euo pipefail` (si `pg_dump` falla, no
queda un archivo vacío que parezca bueno), `gunzip -t`, un tamaño mínimo, `umask 077` (solo vos lo
podés leer), cifrado opcional con [`age`](https://github.com/FiloSottile/age), limpieza de los de
más de 30 días y un aviso opcional a un monitor (`BACKUP_PING_URL`, por ejemplo healthchecks.io:
si un día no avisa, te llega un mail).

1. **En la PC**, una sola vez: `age-keygen -o ~/.age/jarvis.key` (instalalo con `winget install
   FiloSottile.age` o `scoop install age`). Imprime la clave pública (`age1...`). La privada
   (`jarvis.key`) **no va al servidor**: guardala en la PC y en un lugar aparte (gestor de
   contraseñas). Sin ella no se restaura.
2. **En el servidor**: `sudo apt -y install age` y en `crontab -e`:
   ```
   BACKUP_AGE_RECIPIENT=age1...la-clave-publica...
   BACKUP_PING_URL=https://hc-ping.com/<tu-uuid>
   0 4 * * * $HOME/jarvis-estudio/scripts/backup.sh >> $HOME/backups/backup.log 2>&1
   ```
   Probalo a mano una vez: `~/jarvis-estudio/scripts/backup.sh && ls -l ~/backups`. Después del
   primero, poné `BACKUP_MIN_BYTES` en la mitad del tamaño de un backup normal.
3. **Copia fuera del servidor** (un backup en el mismo disco no sirve si el disco o la cuenta de
   Oracle se pierden): desde la PC, una vez por semana,
   `scp -i ~/.ssh/oracle_ulisao 'ubuntu@<IP>:~/backups/jarvis-*.age' ~/backups-jarvis/`.

### 6.3 Restaurar

1. Con los servicios que estén corriendo, detené los que escriben: `docker compose stop web worker beat`.
2. Restaurá (deja la base como estaba en el backup; `--clean --if-exists` borra y recrea las tablas).
   El `.age` se descifra en la PC (es la única que tiene la clave) y se manda descifrado por SSH:
   ```bash
   # en la PC
   age -d -i ~/.age/jarvis.key jarvis-AAAA-MM-DD.sql.gz.age | ssh -i ~/.ssh/oracle_ulisao ubuntu@<IP> \
     'cd ~/jarvis-estudio && gunzip -c | docker compose exec -T postgres psql -U jarvis -d jarvis'
   # backup viejo sin cifrar, en el servidor
   gunzip -c ~/backups/jarvis-AAAA-MM-DD.sql.gz | docker compose exec -T postgres psql -U jarvis -d jarvis
   ```
3. `docker compose up -d`. Al arrancar `web` corre `migrate`, que aplica las migraciones que falten.
4. Verificá: `/gasto` muestra el gasto que había y el admin tiene tus leads.

**Simulacro (una vez por mes):** un backup que nunca se probó no es un backup. Restaurá el último
en una base aparte y mirá que tenga datos, sin tocar la de verdad:

```bash
docker compose exec -T postgres createdb -U jarvis jarvis_simulacro
age -d -i ~/.age/jarvis.key jarvis-AAAA-MM-DD.sql.gz.age | ssh -i ~/.ssh/oracle_ulisao ubuntu@<IP> \
  'cd ~/jarvis-estudio && gunzip -c | docker compose exec -T postgres psql -q -U jarvis -d jarvis_simulacro'
docker compose exec -T postgres psql -U jarvis -d jarvis_simulacro -c 'select count(*) from leads_lead'
docker compose exec -T postgres dropdb -U jarvis jarvis_simulacro
```
(los comandos de `docker compose` van en el servidor, desde `~/jarvis-estudio`).

### 6.4 Mudarse a otro servidor

1. En el servidor nuevo: [sección 1](#1-elegir-y-preparar-el-servidor) (Docker y clonar el repo).
2. Copiá el `.env` **tal cual** (mismas claves). `POSTGRES_PASSWORD` puede cambiar, porque el
   volumen nuevo se crea vacío con la contraseña del `.env` nuevo; lo que **no** hay que cambiar
   es `DJANGO_SECRET_KEY`/`GOOGLE_TOKEN_KEY` si querés conservar la autorización de Google.
3. `docker compose build`, luego solo la base: `docker compose up -d postgres redis` y esperá `healthy`.
4. Restaurá el backup como en 6.3 (pasos 2), y recién ahí `docker compose --profile tunnel up -d`
   (o `docker compose up -d` si `COMPOSE_PROFILES=tunnel` está en `.env`).
5. **Apagá el servidor viejo** (`docker compose down`, sin `-v`) para no tener dos conectores del mismo
   túnel ni dos `beat` mandando el brief. El túnel usa el mismo token: la URL pública no cambia,
   así que no hay que tocar Telegram ni Vapi. Si el dominio **sí** cambia: actualizá
   `PUBLIC_BASE_URL`, corré `set_telegram_webhook` y `sync_vapi_assistant --force`, y cambiá el
   Server URL y el `data-status-url` del widget.
6. Probá `/start`, `/gasto`, `google_calendar_auth --check` y un brief a mano
   (`daily_brief()`, ver 3.6).

> **Nunca corras `docker compose down -v`** salvo que quieras borrar todo: `-v` elimina los
> volúmenes (`pgdata` = tus leads y tu historial, `redisdata`, y también los modelos de voz y
> el caché de npm). `docker compose down` a secas es seguro.
