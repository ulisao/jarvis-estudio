# Troubleshooting de Jarvis

Organizado por síntoma. Cada uno sigue el formato **Síntoma → Causas probables → Cómo
verificar → Cómo arreglar**. Los mensajes de error están copiados del código para que puedas
buscarlos con `Ctrl+F` (o con `docker compose logs ... | rg "texto"`).

Guías relacionadas: [01 — Puesta en marcha](01-puesta-en-marcha.md),
[02 — Arquitectura](02-arquitectura.md) (dónde vive cada cosa), [03 — Uso](03-uso.md).

**Índice**

- [0. Diagnóstico genérico](#0-diagnóstico-genérico)
- [Contenedores que no arrancan](#contenedores-que-no-arrancan)
- [Postgres: la contraseña no coincide](#postgres-la-contraseña-no-coincide)
- [El admin da 404](#el-admin-da-404)
- [El admin no deja iniciar sesión](#el-admin-no-deja-iniciar-sesión)
- [El bot no contesta](#el-bot-no-contesta)
- [El brief no llega (o llega incompleto)](#el-brief-no-llega-o-llega-incompleto)
- [Presupuesto agotado: qué se apaga](#presupuesto-agotado-qué-se-apaga)
- [Errores de Google Places y cuota](#errores-de-google-places-y-cuota)
- [Los leads no se puntúan](#los-leads-no-se-puntúan)
- [`/armar` falla](#armar-falla)
- [Vapi: el webhook da 403 o el sync da 400](#vapi-el-webhook-da-403-o-el-sync-da-400)
- [El widget no aparece o no conecta](#el-widget-no-aparece-o-no-conecta)
- [Google Calendar: `invalid_grant` o no devolvió refresh_token](#google-calendar-invalid_grant-o-no-devolvió-refresh_token)
- [Notion devuelve vacío o no lee una base](#notion-devuelve-vacío-o-no-lee-una-base)
- [El texto libre no responde o tarda](#el-texto-libre-no-responde-o-tarda)
- [Todo "anda" pero con datos de mentira (`JARVIS_PORTS`)](#todo-anda-pero-con-datos-de-mentira-jarvis_ports)
- [La búsqueda de leads no encuentra algo que existe](#la-búsqueda-de-leads-no-encuentra-algo-que-existe)
- [Desapareció la base de datos](#desapareció-la-base-de-datos)
- [Disco lleno o servidor sin recursos](#disco-lleno-o-servidor-sin-recursos)
- [Voz local (`stt`/`tts`)](#voz-local-stttts)

---

## 0. Diagnóstico genérico

Corré esto primero, desde la carpeta del repo, para ubicar el problema antes de leer el resto.

**1. ¿Qué está corriendo?**

```bash
docker compose ps
```

Tienen que estar `postgres` y `redis` en `healthy` y `web`, `worker`, `beat` y `builder` en
`running` (con `--profile tunnel`, también `cloudflared`). Uno en `Restarting` o `Exited` es la
pista. Los servicios con profile apagado (`stt`, `tts`, `cloudflared`) no aparecen: es normal.

**2. Logs del servicio sospechoso**

```bash
docker compose logs --tail 100 web        # o worker, beat, postgres, redis, builder
docker compose logs -f worker             # en vivo (Ctrl+C sale)
docker compose logs web | rg -i "error|traceback|falta"
docker compose --profile tunnel logs --tail 50 cloudflared
```

Qué mirar en cada uno: `web` = admin, webhooks de Telegram y Vapi, texto libre; `worker` =
prospección, puntuación, brief, `/armar`; `beat` = si encola las tareas a horario; `builder`
= compilación de `/armar`.

**3. ¿Responde la web?**

```bash
curl -i http://127.0.0.1:8000/healthz               # desde el servidor: 200 {"status": "ok"}
curl -i https://jarvis.<tu-dominio>/healthz         # desde afuera, por el túnel
```

`/healthz` no usa la base ni Redis: solo prueba que gunicorn vive (y que `migrate` terminó,
porque gunicorn arranca después).

**4. ¿Están sanos base y Redis?**

```bash
docker compose exec postgres pg_isready -U jarvis -d jarvis
docker compose exec redis redis-cli ping            # PONG
docker compose exec web python manage.py check
```

**5. La suite de tests** (no toca nada real; sirve para saber si el código está sano):

```bash
docker compose run --rm --no-deps web pytest
```

**6. Chequeos con la consola de Django**

```bash
docker compose exec web python manage.py shell
```

Y adentro:

```python
from django.conf import settings
settings.PUBLIC_BASE_URL, settings.ALLOWED_HOSTS
bool(settings.TELEGRAM_BOT_TOKEN), settings.TELEGRAM_OWNER_CHAT_ID   # ¿hay claves? (no las imprimas)
bool(settings.ANTHROPIC_API_KEY), bool(settings.GOOGLE_PLACES_KEY), bool(settings.NOTION_TOKEN)
from core import costs
costs.month_total(), dict(costs.month_by_provider())                 # gasto del mes
from core.contracts import registry
{p: registry.is_fake(p) for p in ("notifier","lead_repository","llm_client","call_log","personal_context","personal_writer","service_builder","calendar")}   # todo debería dar False
from apps.leads.models import Lead; Lead.objects.count()
```

**7. ¿Qué está ejecutando Celery ahora?**

```bash
docker compose exec worker celery -A core inspect active       # tareas corriendo
docker compose exec worker celery -A core inspect scheduled    # tareas con countdown (ej. recordatorio a 2 h)
docker compose exec worker celery -A core inspect ping         # ¿responde el worker?
docker compose logs -f beat                                    # cada tarea programada que se encola aparece acá
```

Si `inspect` no responde o tarda, el worker no está conectado a Redis o está caído.

**Después de cambiar `.env`:** `docker compose up -d` (un `restart` **no** relee el `.env`).

---

## Contenedores que no arrancan

**Síntoma:** `docker compose ps` muestra `web`/`worker`/`beat` en `Restarting` o `Exited`; o
`docker compose up` falla.

| Causa probable | Cómo verificar | Arreglo |
| --- | --- | --- |
| Falta la clave en `prod` | `docker compose logs web` → `DJANGO_SECRET_KEY es obligatorio en producción` (`ImproperlyConfigured`) | Completar `DJANGO_SECRET_KEY` en `.env` y `docker compose up -d` |
| Contraseña de Postgres distinta | Ver [la sección siguiente](#postgres-la-contraseña-no-coincide): `password authentication failed for user "jarvis"` | Ahí |
| Puerto 8000 ocupado | `Bind for 127.0.0.1:8000 failed: port is already allocated` | Cambiar `WEB_PORT=8001` en `.env` y `docker compose up -d` (ojo con el túnel SSH y las pruebas locales, que usan ese puerto) |
| Compose viejo | Un error de validación sobre `include` en el `docker-compose.yml` (por ejemplo, algo como `Additional property include is not allowed`; texto exacto no verificado) | Actualizar el plugin Compose a 2.20 o más nuevo (`docker compose version`) |
| Sin memoria | `docker inspect <contenedor> --format '{{.State.OOMKilled}}'` da `true`; o `dmesg` con `Out of memory` | Más RAM/swap; ver [Disco lleno o servidor sin recursos](#disco-lleno-o-servidor-sin-recursos) |
| Imagen desactualizada tras un `git pull` que cambió `requirements.txt`/`Dockerfile` | `ModuleNotFoundError` en el log | `docker compose build && docker compose up -d` |
| Migración que falla | Traceback de `migrate` al inicio de `docker compose logs web` | Leer el error; si es de base, ver el caso de Postgres |
| `cloudflared` en bucle | `docker compose --profile tunnel logs cloudflared` | Token vacío o inválido: revisar `CLOUDFLARE_TUNNEL_TOKEN` |
| `builder`, `stt`, `tts` `unhealthy` | `docker compose ps` | `builder`: `docker compose logs builder`. `stt`/`tts`: ver [Voz local](#voz-local-stttts) |

`beat` solo depende de Redis y `web` espera a que Postgres y Redis estén `healthy`: si
`postgres` no llega a `healthy`, nada más arranca.

---

## Postgres: la contraseña no coincide

**Síntoma:** en `docker compose logs web` (o `worker`) aparece
`FATAL: password authentication failed for user "jarvis"` /
`django.db.utils.OperationalError`. `web` reinicia en bucle y `/healthz` no responde.

**Causa probable:** la contraseña de Postgres se fija **solo la primera vez** que se crea el
volumen `pgdata`. Si levantaste con el default (`jarvis`) o con otro valor y después cambiaste
`POSTGRES_PASSWORD` en `.env`, la base conserva la contraseña vieja. También pasa si el valor
tiene caracteres especiales (`@`, `/`, `:`, `#`...), que rompen la URL `DATABASE_URL`.

**Cómo verificar:**

```bash
rg POSTGRES_PASSWORD .env                 # ¿qué dice el .env?
docker compose exec postgres pg_isready -U jarvis -d jarvis     # la base misma está viva
```

**Cómo arreglar** (dos caminos):

- **Base sin datos importantes (instalación nueva):** borrar el volumen y recrear. **Destruye
  toda la base**:
  ```bash
  docker compose down -v
  docker compose up -d
  ```
- **Base con datos:** poner la contraseña del `.env` dentro de Postgres (por el socket local, que no pide
  contraseña en la imagen oficial; comportamiento no verificado en este repo):
  ```bash
  docker compose exec postgres psql -U jarvis -d jarvis -c "ALTER USER jarvis PASSWORD 'la-del-env';"
  docker compose up -d
  ```
  Usá solo letras y números en la contraseña (`token_hex`) para no romper `DATABASE_URL`.

---

## El admin da 404

**Síntoma:** `/admin/` devuelve `404 Not Found`.

**Causas probables:**

1. **Entraste por el túnel de Cloudflare** (a propósito). `BlockAdminViaTunnelMiddleware`
   (`core/middleware.py`) devuelve 404 a `/admin*` cuando el request trae `Cf-Ray` o
   `Cf-Connecting-Ip`, y además `/admin` no está publicado en el túnel. Es la conducta esperada.
2. La URL está mal (`/admin` sin la barra final redirige, pero `/adm/` da 404).

**Cómo verificar:**

```bash
curl -i http://127.0.0.1:8000/admin/          # desde el servidor: 302 al login
curl -i https://jarvis.<tu-dominio>/admin/    # por el túnel: 404 (correcto)
```

**Cómo arreglar:** abrilo desde el servidor o con túnel SSH
(`ssh -L 8000:127.0.0.1:8000 usuario@servidor` → `http://127.0.0.1:8000/admin/`). Si de verdad
querés el admin desde afuera: publicá un hostname **aparte** en Cloudflare protegido con
Cloudflare Access (Zero Trust → Access → Applications) y poné ese hostname en `ADMIN_HOSTS` en
`.env` (`ADMIN_HOSTS=jarvis-admin.<dominio>`, `docker compose up -d`). No lo actives sin Access:
dejaría el login del admin abierto a internet. `ADMIN_VIA_TUNNEL=true` solo ya no alcanza.

Si el error es `Invalid HTTP_HOST header: '...'. You may need to add '...' to ALLOWED_HOSTS`
(400), entraste por un host que no está en `DJANGO_ALLOWED_HOSTS` (por ejemplo, por la IP del
servidor en vez de `127.0.0.1`): usá el túnel SSH o agregá ese host a la variable.

---

## El admin no deja iniciar sesión

**Síntoma:** al loguearte por `http://127.0.0.1:8000/admin/` vuelve a la pantalla de login, o
aparece `CSRF verification failed`.

**Causa probable (sin verificar):** con `core.settings.prod` las cookies de sesión y CSRF son
`Secure` (`SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`), y algunos navegadores no las guardan
sobre `http://`. Los navegadores modernos suelen tratar `localhost`/`127.0.0.1` como seguros, pero
no está probado en este proyecto. Otras causas: usuario o contraseña mal (¿corriste `createsuperuser`?).

**Cómo verificar:** probá con otro navegador; mirá la consola de red por cookies rechazadas.
`docker compose run --rm web python manage.py shell -c "from django.contrib.auth import get_user_model as g; print(g().objects.filter(is_superuser=True).count())"` debe dar 1 o más.

**Cómo arreglar:** entrar por `localhost` en vez de `127.0.0.1` (o al revés), o usar un
navegador reciente. **No pases el servidor a `core.settings.dev`**: deja `DEBUG=True`, una clave
pública y `ALLOWED_HOSTS="*"` detrás del túnel (por eso dev ya no arranca si hay
`CLOUDFLARE_TUNNEL_TOKEN` o `PUBLIC_BASE_URL` https). Si el login sigue sin andar, entrá por
`https://jarvis-admin.<dominio>/admin/` (Access + `ADMIN_HOSTS`), donde las cookies `Secure` viajan por
HTTPS. Si olvidaste la contraseña: `docker compose run --rm web python manage.py changepassword <usuario>`.

---

## El bot no contesta

**Síntoma:** le mandás `/start` (o cualquier cosa) y no responde nada.

Recorré en este orden; cada punto descarta una capa:

| # | Causa probable | Cómo verificar | Cómo arreglar |
| --- | --- | --- | --- |
| 1 | **Webhook no registrado** | `curl https://api.telegram.org/bot<TOKEN>/getWebhookInfo`: si `url` está vacío, no está registrado; si tiene `last_error_message`, es la pista | `docker compose run --rm web python manage.py set_telegram_webhook --drop-pending` |
| 2 | **Faltan datos para registrarlo** | El comando dice `Falta TELEGRAM_BOT_TOKEN en .env`, `TELEGRAM_WEBHOOK_SECRET tiene que tener 16–256 caracteres A-Z a-z 0-9 _ -` o `PUBLIC_BASE_URL tiene que ser https:// (es '...')` | Completar el `.env` (ver [01, 3.1 y 3.2](01-puesta-en-marcha.md#31-telegram-crear-el-bot-y-tus-datos)), `docker compose up -d` y repetir |
| 3 | **Telegram rechazó `setWebhook`** | `Telegram rechazó setWebhook: <motivo>` (token inválido, URL inaccesible) | Corregir el dato que indica el motivo |
| 4 | **Secreto distinto entre el `.env` y el webhook registrado** | En `web`: `webhook de Telegram con header de secreto inválido` (Telegram recibe 403) o `getWebhookInfo` con `last_error_message` de 403/404 | Si cambiaste `TELEGRAM_WEBHOOK_SECRET`, `docker compose up -d` y volver a `set_telegram_webhook`. Con el path mal el webhook responde 404 |
| 5 | **Túnel caído o sin la ruta `^/tg/.*`** | `curl -i https://jarvis.<tu-dominio>/healthz` desde afuera; `docker compose --profile tunnel logs cloudflared`; revisar los *Public Hostnames* | `docker compose --profile tunnel up -d`; agregar el path `^/tg/.*` (y `^/voice/.*`, `^/healthz$`) |
| 6 | **Mensaje de otro chat: se ignora en silencio** | En `web`: `update N de chat no autorizado <id>: ignorado`. Si el `<id>` es el tuyo, `TELEGRAM_OWNER_CHAT_ID` está mal | Poner en `TELEGRAM_OWNER_CHAT_ID` el `chat.id` correcto y `docker compose up -d` |
| 7 | **El bot no puede escribirte** | Al mandar el mensaje de prueba de [01, 3.1](01-puesta-en-marcha.md#31-telegram-crear-el-bot-y-tus-datos) sale `falta TELEGRAM_BOT_TOKEN` / `falta TELEGRAM_OWNER_CHAT_ID`, o `Telegram` devuelve un error (chat que nunca le escribió al bot) | Mandale `/start` a tu bot desde tu cuenta; revisar token y chat id |
| 8 | **`web` caído o sin `PUBLIC_BASE_URL` en `ALLOWED_HOSTS`** | `docker compose ps`; `Invalid HTTP_HOST` en el log de `web` | Ver [Contenedores que no arrancan](#contenedores-que-no-arrancan); `PUBLIC_BASE_URL` agrega su host solo, pero solo si está bien escrita |

Notas:

- Si el webhook llega pero un handler falla, el error se loguea y Telegram recibe 200 igual (para
  que no reintente en bucle): el síntoma es "no contesta" y el motivo está en `docker compose logs web`.
- `getUpdates` (para averiguar tu chat id) **no funciona** mientras haya un webhook registrado;
  usá @userinfobot.

---

## El brief no llega (o llega incompleto)

**Síntoma A: a las 07:30 (lunes a viernes) no llega nada.**

| Causa probable | Cómo verificar | Cómo arreglar |
| --- | --- | --- |
| `beat` caído (es el que dispara la tarea) | `docker compose ps`; `docker compose logs --tail 50 beat` (tiene que haber `Scheduler: Sending due task daily_brief ...` a las 07:30) | `docker compose up -d`; si reinicia, ver su log |
| `worker` caído o sin conexión a Redis (la tarea se encola y nadie la ejecuta) | `docker compose logs --tail 50 worker`; `docker compose exec worker celery -A core inspect ping` | `docker compose restart worker`; revisar Redis |
| Es sábado o domingo | El brief es solo `mon-fri` (`CELERY_BEAT_SCHEDULE`) | Es lo esperado |
| Hora | Los horarios van en hora de Córdoba (`CELERY_TIMEZONE`), **independiente de la zona horaria del servidor**. Si llega a otra hora, mirá `docker compose logs beat` y compará | `docker compose exec web python -c "import django,os;os.environ['DJANGO_SETTINGS_MODULE']='core.settings.prod';django.setup();from django.conf import settings;print(settings.CELERY_TIMEZONE)"` debe dar `America/Argentina/Cordoba` |
| El envío a Telegram falló | En `worker`: `daily_brief: no se pudo enviar el brief` | Ver [El bot no contesta](#el-bot-no-contesta) puntos 6-7 (token/chat id) |
| El servidor estaba apagado a las 07:30 | El brief **no se recupera** (es un cron, no reintenta) | Pedirlo a mano: `docker compose exec web python manage.py shell -c "from apps.bot.tasks import daily_brief; daily_brief()"` |

**Síntoma B: llega pero con secciones vacías o con avisos.**

- `⚠️ No pude leer Notion ni el calendario (mirá los logs).` / `⚠️ No pude leer los vencimientos ...` /
  `⚠️ No pude leer los leads ...` / `⚠️ No pude leer las llamadas ...`: esa fuente falló por
  una excepción; el resto del brief sale igual. El motivo está en `docker compose logs worker`
  (`docker compose logs worker | rg -i "notion|calendar|brief"`).
- `⚠️ No pude armar el brief hoy (mirá los logs).`: falló el armado completo; mismo lugar.
- **"Nada agendado para hoy" aunque tengas cosas en Notion:** Notion y Calendar **no fallan
  en voz alta**: si Notion o Google fallan, se loguea el error y la sección sale vacía (sin "No pude
  leer"). Ver [Notion devuelve vacío](#notion-devuelve-vacío-o-no-lee-una-base) y
  [Google Calendar](#google-calendar-invalid_grant-o-no-devolvió-refresh_token).
- **"Top leads" vacío:** no hay leads `sugerido` ni `mas_tarde` vencidos. Ver
  [Los leads no se puntúan](#los-leads-no-se-puntúan).
- **El resumen del principio es una plantilla con conteos** (no una frase de la IA): falló Haiku o
  no hay presupuesto (esto es lo esperado en ese caso; el resto del brief no cambia).
- **Botones que no responden** después de días: el brief se re-renderiza con datos actuales; si el
  lead fue borrado del CRM dice `Ese lead ya no existe (¿lo borraron del CRM?)`.

---

## Presupuesto agotado: qué se apaga

`/gasto` te dice el estado. Con el gasto del mes (mes calendario, hora de Córdoba):

| Gasto | Qué pasa | Cómo lo ves |
| --- | --- | --- |
| **Desde USD 9** (`BUDGET_HARD_STOP_USD`) | Se apagan voz (Vapi), Sonnet y Places. Sigue Haiku hasta USD 10 | `/gasto`: `⚠️ Pasaste el corte de USD 9,00: apagados voz (Vapi), Sonnet y Places. Solo sigue Haiku ...` |
| **USD 10** (`MONTHLY_BUDGET_USD`) | Apagado todo | `/gasto`: `⛔ Llegaste al presupuesto: está todo apagado (IA, Places y voz) hasta el mes que viene.` |

Comportamientos concretos:

- **Texto libre:** `💸 Se agotó el presupuesto de IA del mes, así que no puedo interpretar mensajes. Usá los comandos (/help).` Los comandos `/...` siguen andando.
- **Brief:** sigue llegando; el resumen de arriba pasa a plantilla con conteos.
- **`/armar`:** con Sonnet cortado usa Haiku (`⚠️ Sonnet está cortado por presupuesto: se va a usar el modelo económico (Haiku)...`). Sin ninguno: `⛔ No hay presupuesto ni para el modelo económico (Haiku) este mes: no puedo armarlo.` (sin botón), o al terminar `⛔ No pude armar ...: no queda presupuesto de IA este mes. Mirá /gasto.`
- **Places / `/buscar ahora`:** `⚠️ Places está apagado por presupuesto: la corrida no va a traer nada.`; el resumen semanal dice `⚠️ Se cortó por cupo de Places o presupuesto del mes.`
- **Puntuación:** en el log de `worker`: `score_pending: sin presupuesto, no se puntúan N leads (...)`. No reintenta hasta el domingo siguiente.
- **Voz:** el widget muestra "Escribinos por WhatsApp" (`/voice/status` → `"reason": "presupuesto"`); si una llamada ya estaba en curso, el asistente dice `SIN_SERVICIO: ...` en las tools y `Ahora no podemos atender llamadas...`.
- Los tres casos vuelven solos el día 1 del mes siguiente.

**Si el gasto no cuadra:** admin → **gastos de API** (`/admin/costs/apicost/`) fila por fila; comparar con la
consola de Anthropic. Si los precios de `apps/llm/pricing.py` no son los actuales, el gasto local
estará mal (ver [01, 3.3](01-puesta-en-marcha.md#33-anthropic-claude)). Para subir el techo temporalmente: `MONTHLY_BUDGET_USD` y
`BUDGET_HARD_STOP_USD` en `.env` y `docker compose up -d` (acordate de mantener el spend limit de
Anthropic acorde).

---

## Errores de Google Places y cuota

**Síntoma:** el resumen semanal (o `/buscar ahora`) trae 0 leads nuevos, `⚠️ Se cortó por cupo ...`
o `⚠️ Errores: N (ver logs)`; o dice `no corrió, falta GOOGLE_PLACES_KEY en .env`.

Mensajes del código y qué significan (buscá en `docker compose logs worker | rg -i places`):

| Mensaje | Causa | Arreglo |
| --- | --- | --- |
| `falta GOOGLE_PLACES_KEY en .env` (`🔎 Prospección semanal: no corrió, falta GOOGLE_PLACES_KEY en .env.`) | Sin clave | Ver [01, 3.6](01-puesta-en-marcha.md#36-google-places-facturación-y-cuotas) |
| `cupo mensual de Places agotado (X/Y requests)` | Llegaste a `PLACES_MONTHLY_REQUEST_LIMIT` (900) del mes | Esperar al mes siguiente, o subir el límite en `.env` (cuidado con el gratis de Google) |
| `presupuesto del mes agotado (core.costs)` | El gasto total llegó a USD 9 | Ver [Presupuesto agotado](#presupuesto-agotado-qué-se-apaga) |
| `Places 403: ...` | La clave no sirve: API no habilitada (¿habilitaste **Places API (New)**?), restricción de API/IP (¿cambió la IP del servidor?), facturación no vinculada. El texto de Google trae el motivo | Corregir en Google Cloud Console (ver [01, 3.6](01-puesta-en-marcha.md#36-google-places-facturación-y-cuotas)); si la restricción es por IP, ponerla en *Ninguna* o actualizar la IP |
| `Places 400: ...` | Request inválido (revisar el texto) | Leer el detalle en el log |
| `Places 429: ...` | Superaste una cuota (por ejemplo, el tope diario que configuraste en Google) | Esperar al reinicio de la cuota o subirla |
| `Places: error de red: ...` | Sin salida a internet o DNS | Verificar la red del servidor |
| `Places: respuesta no es JSON` | Respuesta rara (proxy, error de Google) | Reintentar; mirar el log |

Para diagnosticar aislado (gasta 1 request):

```bash
docker compose run --rm web python manage.py shell -c "from apps.leads import places; print(places.search('ferretería','Marcos Juárez, Córdoba')[:2]); print(places.remaining_requests())"
```

Y el contador del mes: `/gasto` (líneas `📍 Google Places ... requests, quedan N este mes`).

---

## Los leads no se puntúan

**Síntoma:** hay leads (`nuevo`) pero nunca pasan a `sugerido`; el brief no trae "Top leads".

**Cómo funciona:** la puntuación corre **solo los domingos a las 04:00** (`score_pending`) y
cada 30 minutos `collect_scores` cobra los batches terminados. Un lead recién buscado no se
puntúa hasta el domingo siguiente.

| Causa probable | Cómo verificar | Cómo arreglar |
| --- | --- | --- |
| Todavía no fue domingo | Leads en `nuevo` en `/admin/leads/lead/` (filtro por estado) | Esperar, o correr a mano: `docker compose exec web python manage.py shell -c "from apps.llm.tasks import score_pending; print(score_pending())"` |
| Falta la clave | `falta ANTHROPIC_API_KEY en .env` en el log (la tarea falla con esa excepción) | Cargarla; ver [01, 3.3](01-puesta-en-marcha.md#33-anthropic-claude) |
| Sin presupuesto | `score_pending: sin presupuesto, no se puntúan N leads` | Ver [Presupuesto agotado](#presupuesto-agotado-qué-se-apaga) |
| El batch nunca terminó (más de **29 horas**) | `/admin/llm/scorebatch/`: estado `fallido`; log `Batch <id> vencido (creado ...) sin resultados: fallido, N leads liberados` | Es esperado: los leads vuelven a estar disponibles el domingo siguiente (o corré `score_pending` a mano) |
| El batch sigue `abierto` | Log `collect_scores: batch <id> todavía en proceso` (normal por horas) | Esperar (Batch API tarda de minutos a horas) |
| Falla al cobrarlo | Log `collect_scores: no se pudo cobrar el batch <id>` | Leer el traceback justo arriba en `worker` |
| Respuestas inválidas | Algunos leads siguen `nuevo` tras cerrarse el batch (las respuestas no válidas se descartan) | Se reintentan en el próximo `score_pending` |
| `beat` o `worker` caídos | `docker compose ps` | Levantarlos |

Un lead solo pasa de `nuevo` a `sugerido` si seguía `nuevo` al cobrar el batch: si lo tocaste antes
(contactar/descartar), conserva tu estado y solo guarda el score.

---

## `/armar` falla

**Síntoma:** el mensaje de resultado dice `Sin preview: ...` o `⚠️ ...`, o nunca llega.

Primero, el error crudo está en el admin: **Deliverables** → el borrador → campo `error`
(`/admin/factory/deliverable/`), y en `docker compose logs worker | rg -i "deliverable|armar|builder"`.

| Mensaje | Causa | Cómo verificar / arreglar |
| --- | --- | --- |
| `⚠️ No pude encolar el armado (¿está Redis/worker?). Mirá los logs y probá de nuevo.` | Redis caído o el broker no responde | `docker compose exec redis redis-cli ping`; `docker compose up -d redis worker` |
| El mensaje se queda en `⏳ Armando ...` sin resultado | `worker` caído o ocupado (concurrencia 2), o el build tarda (tope de compilación: 15 min) | `docker compose logs -f worker`; `docker compose exec worker celery -A core inspect active` |
| `Ya lo estoy armando` | Doble toque; el candado dura 15 minutos por mensaje | Esperar o mandar `/armar` de nuevo (mensaje nuevo, candado nuevo) |
| `⚠️ Falló el armado de ... (error inesperado, mirá los logs)` | Excepción no prevista | Traceback en `worker` |
| `⚠️ No pude armar ...: el lead ya no existe.` / `No existe el lead #N.` | Id inexistente | Buscarlo con `/lead <nombre>` |
| `⛔ No pude armar ...: no queda presupuesto de IA este mes.` | Presupuesto | [Presupuesto agotado](#presupuesto-agotado-qué-se-apaga) |
| `Sin preview: El contenido no validó contra schema.json (después de un reintento):` + lista | La IA generó un JSON inválido dos veces (se consumen dos llamadas) | Reintentar `/armar` (a veces sale bien); si es sistemático, revisar el prompt en `apps/llm/prompts/content_<plantilla>.md` y el `schema.json` de `templates_repo/<plantilla>/` |
| `Sin preview: No compiló la plantilla: no se pudo hablar con el builder en http://builder:8787 (...); ¿está levantado el servicio `builder`?` | El servicio `builder` está caído | `docker compose ps`; `docker compose up -d builder`; `docker compose logs builder` |
| `No compiló la plantilla: el builder devolvió HTTP 4xx/5xx` + log de `npm` | Falló `npm ci`/`npm run` dentro del `builder` (sin internet, sin memoria, dependencia rota) | El log de npm viene en el mensaje (últimos 2000 caracteres); `docker compose logs builder`; verificar RAM y red |
| `No compiló la plantilla: la compilación no generó ...` | El build terminó sin la salida esperada (`out/`, `dist/flow.json`, `dist/assistant.json`) | Log de npm en el mismo mensaje |
| `Build local listo, pero no se subió el preview: faltan CLOUDFLARE_API_TOKEN y/o CLOUDFLARE_ACCOUNT_ID en .env. Sitio en <ruta>` | Credenciales de Pages ausentes | Ver [01, 3.7](01-puesta-en-marcha.md#37-cloudflare-pages-para-armar) y `docker compose up -d` |
| `No se pudo subir el preview a Cloudflare Pages: Cloudflare Pages: <paso> falló (HTTP 401/403): ...` | Token sin permiso **Account → Cloudflare Pages → Edit**, o de otra cuenta, o `CLOUDFLARE_ACCOUNT_ID` mal | Regenerar el token con ese permiso; confirmar el Account ID |
| `No se pudo subir el preview a Cloudflare Pages: ... (HTTP 4xx)` en un paso de upload / `check-missing` / hashes | **Riesgo abierto conocido:** `apps/factory/pages.py::asset_hash` calcula sha256 y `wrangler` usa blake3; la subida directa nunca se probó contra Cloudflare real | Si es el primer intento real y falla la subida de assets: hay que agregar `blake3` a `requirements.txt` y cambiar `asset_hash` (rebuild). Mientras tanto el sitio compilado queda en `builds/<lead>-<fecha>/out` |
| `Cloudflare Pages: ... el deployment no devolvió una URL https` | Respuesta inesperada de Cloudflare | Mirar el proyecto `jv-...` en Workers & Pages |
| Bot / recepcionista: "El JSON quedó en el servidor: <ruta>" pero no lo encontrás | Está en `./builds/` del repo del servidor, no en el admin | Ver [03, `/armar`](03-uso.md#el-deliverable-en-el-admin) |

Para reproducir sin Telegram: el comando de shell de
[01, 3.7](01-puesta-en-marcha.md#37-cloudflare-pages-para-armar) imprime `preview_url`, `campos_completar` y `error`.
Comprobación rápida del builder: `docker compose exec worker python -c "import urllib.request; print(urllib.request.urlopen('http://builder:8787/health').read())"` → `{"ok": true}`.

---

## Vapi: el webhook da 403 o el sync da 400

### Webhook 403

**Síntoma:** en el log de Vapi/`Call Logs` las tools no responden; en `docker compose logs web`:
`webhook de Vapi con secreto ausente o inválido`.

**Causas probables:**

1. `VAPI_WEBHOOK_SECRET` vacío en `.env`: sin secreto el webhook **no acepta nada**.
2. El secreto del `.env` no es el que subió el asistente a Vapi (cambiaste el `.env` pero no
   re-sincronizaste). Vapi lo manda en el header `X-Vapi-Secret`.

**Cómo verificar** (probá tu propio endpoint):

```bash
curl -i -X POST https://jarvis.<tu-dominio>/voice/webhook \
  -H 'Content-Type: application/json' -H 'X-Vapi-Secret: <el de .env>' \
  -d '{"message":{"type":"status-update"}}'
# 200 con {} = el secreto y el túnel están bien; 403 = secreto mal; 400 = falta message.type
```

**Cómo arreglar:** poné el secreto en `.env`, `docker compose up -d` y
`docker compose run --rm web python manage.py sync_vapi_assistant --force` (re-sube el header al
asistente). Confirmá también que el túnel publica `^/voice/.*`.

### Sync 400 o errores del comando

`sync_vapi_assistant` termina con `Vapi rechazó el sync: POST /assistant → 400: <detalle>` (o
`PATCH /assistant/<id> → 400: ...` al actualizar).
El detalle dice qué campo rechazó Vapi. Los nombres de campo dudosos (no verificados contra la API
real) son `server.headers`, `artifactPlan.recordingEnabled`, `model.model` (puede pedir un id con
fecha), `voice` (`azure` / `es-AR-ElenaNeural`) y `messagePlan`: se editan en `apps/voice/assistant.json`.
Usá `--dry-run` para ver el JSON resuelto sin mandar nada. Otros mensajes:

| Mensaje | Causa |
| --- | --- |
| `Falta VAPI_PRIVATE_KEY en .env (dashboard de Vapi → API Keys → Private)` | Sin clave privada |
| `PUBLIC_BASE_URL tiene que ser https:// para el webhook de Vapi (es '...')` | Falta el túnel / `PUBLIC_BASE_URL` |
| `Aviso: VAPI_WEBHOOK_SECRET vacío; el webhook se registra sin header de secreto.` | Cargar el secreto (si no, el webhook va a dar 403) |
| `assistant.json inválido: ...` | JSON roto en `apps/voice/assistant.json` |
| `GET /assistant → 401` / `... → 401: ...` | Clave privada incorrecta |
| `Sin cambios: Jarvis Estudio (...)` | No cambió la config: usá `--force` si querés subir igual |

Si Vapi pide credenciales del modelo, cargalas en el dashboard (Provider Credentials → Anthropic).

---

## El widget no aparece o no conecta

**Síntoma:** en la web del estudio no aparece el botón, o aparece "Escribinos por WhatsApp" en vez
del botón de voz, o el botón falla al tocarlo.

Primero mirá qué dice el estado público:

```bash
curl -i https://jarvis.<tu-dominio>/voice/status
```

| Lo que ves | Causa | Arreglo |
| --- | --- | --- |
| No aparece nada en la web, y en la consola del navegador hay un error de **CORS** (`blocked by CORS policy`) | El origen de tu web no está en `VOICE_WIDGET_ORIGINS`. Tiene que ser el **origen** exacto (esquema + dominio, sin path ni `/` final); con y sin `www` son dos orígenes | `VOICE_WIDGET_ORIGINS=https://www.<estudio>.com,https://<estudio>.com` en `.env`, `docker compose up -d` |
| `"enabled": false, "reason": "sin_configurar"` | Falta `VAPI_PUBLIC_KEY`, o no hay asistente sincronizado (ni `VAPI_ASSISTANT_ID`) | Cargar la clave pública y correr `sync_vapi_assistant` |
| `"enabled": false, "reason": "presupuesto"` | Gasto del mes ≥ USD 9 (o estimación de llamada que no entra) | [Presupuesto agotado](#presupuesto-agotado-qué-se-apaga) |
| Muestra WhatsApp en vez de voz | Es el modo "deshabilitado": el widget muestra `whatsapp_url` (`VOICE_WHATSAPP_URL`) | Resolver el motivo de arriba. Sin `whatsapp_url` no muestra nada |
| `curl` no responde, 404 o error de Cloudflare | El túnel no publica `^/voice/.*` o está caído | Revisar *Public Hostnames* y `cloudflared` |
| El botón aparece pero al tocar falla | SDK de Vapi (`SDK_VERSION` de `web_widget/jarvis-voice.js`, cargado de jsDelivr) no carga, o el micrófono está bloqueado (solo funciona en **https**), o la página del estudio no es https | Abrir `https://cdn.jsdelivr.net/npm/@vapi-ai/web@2.3.8/+esm` (tiene que devolver JS); si no, cambiar `SDK_VERSION`. Probar con `.../voice/widget/demo.html?status=...` |
| Un cambio en el widget no se ve | El navegador cachea el JS 5 minutos (`max-age=300`) | Recargar sin caché |
| Las llamadas conectan pero las tools no hacen nada | El webhook no llega (ver [403](#webhook-403)) | Ver arriba |

---

## Google Calendar: `invalid_grant` o no devolvió refresh_token

**Síntoma:** el "Hoy" del brief no trae eventos de Google; la voz solo ofrece la franja lun–vie
18–21; `schedule_callback` te avisa `⚠️ (no se pudo agendar en el calendario: agendalo a mano)`; o
`google_calendar_auth` falla.

| Mensaje / síntoma | Causa | Arreglo |
| --- | --- | --- |
| `Google rechazó el token (invalid_grant: ...); volver a autorizar` | El refresh token venció o fue revocado. **Con la app de OAuth en modo Testing vence a los 7 días** | Pasar la app a *In production* (sin verificar) en la pantalla de consentimiento y reautorizar: `google_calendar_auth` (paso 1) → `--code '<URL>'` (paso 2) |
| `Google Calendar sin autorizar: correr manage.py google_calendar_auth` | Nunca se autorizó, o se borró la credencial en el admin | Autorizar ([01, 3.5](01-puesta-en-marcha.md#35-google-calendar-oauth)) |
| `Google no devolvió refresh_token: revocá el acceso en https://myaccount.google.com/permissions y volvé a autorizar` | Google solo entrega el refresh token en la primera autorización de esa app/cuenta | Revocar "Jarvis" en esa página y repetir la autorización |
| `no se puede descifrar el token de Google (¿cambió GOOGLE_TOKEN_KEY/SECRET_KEY?): volver a correr manage.py google_calendar_auth` | Cambió `DJANGO_SECRET_KEY` (o `GOOGLE_TOKEN_KEY`) después de autorizar. El token se cifra con esa clave | Reautorizar. Para evitarlo en el futuro, fijá `GOOGLE_TOKEN_KEY` y no la cambies |
| `faltan GOOGLE_OAUTH_CLIENT_ID / GOOGLE_OAUTH_CLIENT_SECRET` | Variables ausentes | Completar `.env`, `docker compose up -d` |
| `Google devolvió error: access_denied` (al pegar el `--code`) | Rechazaste el consentimiento, o tu cuenta no es *test user* mientras la app está en Testing | Agregarla como test user o pasar a producción |
| `--code vacío` | Pegaste una URL vacía o cortada | Copiar la URL entera (con comillas simples) |
| `no se pudo hablar con Google OAuth: ...` / `no se pudo hablar con Google Calendar: ...` | Red | Verificar la salida a internet |
| `Google Calendar 403: ...` / `freeBusy con errores para 'primary'` | API sin habilitar o `GOOGLE_CALENDAR_ID` erróneo | Habilitar **Google Calendar API**; revisar el id (`primary` por defecto) |

Verificación rápida: `docker compose run --rm web python manage.py google_calendar_auth --check`
→ `OK: calendario 'primary' responde; N bloque(s) ...`. Si el calendario cae, el sistema no se rompe:
la voz cae a la franja fija (`CALENDAR_SLOTS`) y el brief muestra solo Notion (el error queda en
`docker compose logs worker`: `Google Calendar no disponible; 'hoy' sin eventos: ...`).

---

## Notion devuelve vacío o no lee una base

**Síntoma:** el brief dice `Nada agendado para hoy.` aunque tengas cosas; el bot no puede anotar
recordatorios o ideas.

Los errores de **lectura** no se muestran en el brief: se loguean y la base sale vacía.
`docker compose logs worker | rg -i notion` dice cuál:

| Log / mensaje | Causa | Arreglo |
| --- | --- | --- |
| `Notion: falta NOTION_TOKEN; contexto personal vacío` | Sin token | `NOTION_TOKEN` en `.env` y `docker compose up -d` |
| `Notion: no hay fuentes activas con database_id; contexto personal vacío` | No cargaste ids o no marcaste `activo` | Admin → **fuentes de Notion** (`/admin/personal/notionsource/`) |
| `Notion: no pude leer la base <nombre> (<id>)` + traceback | La base no está **compartida con la integración** (Connections en Notion), id equivocado, o **el nombre de `prop_fecha` no coincide** con la propiedad de fecha real (Notion responde 400 al filtrar) | Compartir la base con `Jarvis`; corregir `database_id` / `prop_fecha` / `prop_titulo` en el admin |
| Aparece la base pero sin ítems | El filtro es por fecha de hoy/esta semana y no cuenta lo ya terminado (estados de `estados_hechos`, o checkbox tildado) | Revisar `prop_estado` y `estados_hechos` |
| Cambiaste algo en Notion y no lo ves | **Caché de 10 minutos** | Admin → fuentes de Notion → acción "Vaciar la caché de Notion (releer en el próximo mensaje)" |

Escritura (recordatorios e ideas por Telegram), mensaje `⚠️ No pude anotarlo en <base>: ...`:

| Mensaje | Causa | Arreglo |
| --- | --- | --- |
| `Falta NOTION_TOKEN: no puedo escribir en Notion.` (`NotionNotConfigured`) | Sin token | Cargarlo |
| `La base '<nombre>' no tiene id de Notion: cargalo en el admin (Fuentes de Notion).` | Falta `database_id` (típico de **Ideas**, que se siembra sin id) | Cargarlo en el admin |
| `Notion devolvió 404 en GET /v1/databases/<id>: ...` | Base no compartida con la integración, o id equivocado | Conectar la integración a la base |
| `Notion devolvió 400/401/403 en POST /v1/pages: ...` | Token sin **Insert content**, o propiedad requerida | Revisar las capabilities de la integración |
| `No conozco la base de Notion '<x>'. Puedo escribir en: ...` / `La base '<x>' es solo de lectura. ...` | Base no escribible | Marcar `escribible` en el admin (solo Ideas, Compromisos y agenda y Académico lo traen) |
| `El cliente de escritura de Notion no permite <MÉTODO> <ruta>` | Bloqueo de seguridad intencional: Jarvis solo puede `GET /v1/databases/{id}` y `POST /v1/pages` | Es una decisión de diseño (Jarvis no edita ni borra) |

Nota: "Ideas" inactiva y sin propiedad "Fecha" es lo correcto; si la activás y no tiene fecha, el
query del brief falla con 400 y se loguea.

---

## El texto libre no responde o tarda

**Síntoma:** escribís un mensaje y no hay respuesta, o llega tarde/duplicado.

Mensajes del bot y su causa:

| Respuesta | Causa | Arreglo |
| --- | --- | --- |
| `🤔 No entendí qué querés que haga...` | Intención `otro`, o el JSON de Haiku no se pudo interpretar (no reintenta para no gastar) | Reformular; probar de nuevo |
| `⚠️ No pude interpretar el mensaje ahora. Probá de nuevo en un rato o usá los comandos (/help).` | Error en la llamada al LLM (clave inválida, sin red, `LLMNotConfigured: falta ANTHROPIC_API_KEY en .env`) | `docker compose logs web \| rg -i "lenguaje natural"` |
| `💸 Se agotó el presupuesto de IA del mes ...` | Presupuesto | [Presupuesto agotado](#presupuesto-agotado-qué-se-apaga) |
| `⚠️ No pude anotarlo en <base>: ...` | Falla de Notion | [Notion](#notion-devuelve-vacío-o-no-lee-una-base) |
| `🔇 La voz está desactivada por ahora ...` | Mandaste audio/nota de voz | Solo texto (decisión vigente) |
| Silencio total | El bot no está recibiendo updates | [El bot no contesta](#el-bot-no-contesta) |

**El límite de 30 s de gunicorn:** el mensaje libre se procesa **dentro del request del webhook**
(contenedor `web`), y el `gunicorn` de `docker-compose.yml` no tiene `--timeout`, o sea el default
de 30 segundos. Si Anthropic tarda más (o se cuelga), gunicorn mata el proceso y en el log de `web`
aparece `WORKER TIMEOUT` (`[CRITICAL] WORKER TIMEOUT (pid:...)`). Telegram no recibe respuesta y
**puede reintentar** el mensaje (posibles duplicados). Para verificar: `docker compose logs web | rg -i timeout`.
Arreglo: reintentar; si es frecuente, subir el timeout en el `command` de `web` de `docker-compose.yml`
(agregando `--timeout 60` a `gunicorn`) y `docker compose up -d web`. Es un cambio de configuración,
no de lógica.

---

## Todo "anda" pero con datos de mentira (`JARVIS_PORTS`)

**Síntoma:** el bot responde pero el brief no incluye tus datos reales, o los avisos no llegan a
Telegram, o `/armar` "arma" cosas raras. Nada da error.

**Causa:** si un puerto no está en `JARVIS_PORTS` (`core/settings/base.py`), o está vacío, el registro
usa el **fake en memoria** de ese puerto. Además las implementaciones se **cachean por proceso**: si
cambiaste `JARVIS_PORTS` y no reiniciaste, sigue la vieja. También pasa si el proceso usa
`core.settings.test` (`JARVIS_PORTS={}`) por error.

**Cómo verificar:**

```bash
docker compose exec web python manage.py shell -c "from core.contracts import registry; print({p: registry.is_fake(p) for p in ('notifier','lead_repository','llm_client','call_log','personal_context','personal_writer','service_builder','calendar')})"
docker compose exec worker env | rg DJANGO_SETTINGS_MODULE
```

Todo tiene que dar `False`, y el módulo de settings tiene que ser `core.settings.prod` (o `dev`), nunca `test`.

**Cómo arreglar:** restaurar las 8 entradas de `JARVIS_PORTS` (`git diff core/settings/base.py`
muestra qué cambió) y `docker compose restart web worker beat`.

---

## La búsqueda de leads no encuentra algo que existe

**Síntoma:** `/lead Juarez` o `/armar landing Ferreteria` dicen `No encontré leads con «...»`, pero el
lead existe como `Juárez` / `Ferretería`.

**Causa:** la búsqueda es por **nombre**, sin distinguir mayúsculas pero **sí acentos** (`icontains`,
sin normalizar tildes), y solo mira el campo nombre (no rubro ni localidad). Es un límite conocido.

**Arreglo:** escribí el nombre con sus tildes, o usá el **id** (`/lead 12`, `/armar landing #12`;
el id sale de `/pendientes`, del admin o de la ficha). En el admin la búsqueda también busca por
teléfono, dirección, web y `place_id`.

---

## Desapareció la base de datos

**Síntoma:** el admin está vacío después de reiniciar o recrear cosas; no hay leads ni historial.

**Causa más probable:** se corrió **`docker compose down -v`**. La opción `-v` borra los volúmenes:
`pgdata` (toda la base: leads, historial, llamadas, entregables, gastos, credencial de Google),
`redisdata`, `voice_models` y `factory_npm_cache`. Otra: se borró el volumen a mano
(`docker volume rm`) o se recreó tras un desajuste de contraseña
([sección](#postgres-la-contraseña-no-coincide)).

**Cómo verificar:** `docker volume ls | rg pgdata` y `docker compose exec web python manage.py shell -c "from apps.leads.models import Lead; print(Lead.objects.count())"`.

**Cómo arreglar:** restaurar desde un backup ([01, sección 6.3](01-puesta-en-marcha.md#63-restaurar)).
Sin backup no hay recuperación: los leads se pueden volver a generar con `/buscar ahora`, pero se
pierden notas, estados e historial. Lo demás (Notion, Calendar, Vapi) está afuera y sigue intacto.
**Usá `docker compose down` a secas; nunca `-v` si te importan los datos.**

---

## Disco lleno o servidor sin recursos

**Síntoma:** `postgres` no arranca o se cuelga, errores `No space left on device`, `/armar` falla en
`npm ci`, el sistema se pone lentísimo, contenedores que se reinician solos.

**Causas probables (disco):** logs de Docker sin rotar; imágenes viejas; la carpeta `builds/` (cada
build trae su propio `node_modules` y nada la limpia sola); los volúmenes de voz (`voice_models`)
o el cache de npm; backups acumulados.

**Cómo verificar:**

```bash
df -h                                  # espacio por partición
docker system df                       # qué ocupa Docker (imágenes, contenedores, volúmenes)
du -sh builds ~/backups                # cuánto ocupan los builds y los backups
docker compose exec postgres du -sh /var/lib/postgresql/data
```

**Cómo arreglar:**

- Builds viejos: borrar carpetas de `builds/` que ya no uses (`sudo rm -rf builds/<carpeta>`; los
  archivos son de `root`).
- Imágenes y capas sin uso: `docker image prune` (o `docker system prune`, que borra contenedores
  parados, redes e imágenes sin uso; **sin** `--volumes` no toca tus datos). No uses `--volumes`.
- Logs de Docker: configurar rotación (ver [01, 1.3](01-puesta-en-marcha.md#13-sistema-base)).
- Backups viejos: limpiarlos.

**Servidor con poca RAM o disco al límite (síntomas y chequeos):**

```bash
free -h && swapon --show         # ¿poca RAM / swap agotado?
docker stats --no-stream         # consumo por contenedor
dmesg | rg -i "error|oom|i/o"    # errores de disco o procesos matados por falta de memoria
```

Señales de que hay que agrandar el plan del VPS o mudarse: `OOMKilled` seguido, errores de I/O en
`dmesg` o el disco del plan siempre al límite. Como todo el estado está en `pgdata` y `.env`, la
mudanza es simple ([01, 6.4](01-puesta-en-marcha.md#64-mudarse-a-otro-servidor)): **mantené backups
fuera del VPS** (los snapshots del proveedor no reemplazan un `pg_dump`).

---

## Voz local (`stt`/`tts`)

Solo si activaste el profile `voice` ([01, sección 5](01-puesta-en-marcha.md#5-opcional-voz-local)).
Recordá que el bot **no usa** estos servicios (audio → `La voz está desactivada por ahora`).

| Síntoma | Causa | Arreglo |
| --- | --- | --- |
| `stt`/`tts` en `starting` o `unhealthy` un buen rato | La primera vez descargan modelos (~500 MB Whisper, ~110 MB Piper); el healthcheck espera hasta 10 minutos | Esperar; `docker compose --profile voice logs -f stt` |
| `unhealthy` después de esperar | Sin internet para bajar los modelos, o sin memoria | Ver logs; revisar red y RAM (`OOMKilled`) |
| `voice_selftest`: `stt no disponible: ...` / `tts no disponible: ...` | El servicio no está levantado o no responde | `docker compose --profile voice up -d stt tts`; `docker compose --profile voice ps` |
| `stt respondió <código>: ...` / `tts respondió <código>: ...` | Error interno del servicio | Logs del servicio |
| `tts no devolvió un .ogg válido` | Falla de Piper/ffmpeg | `docker compose --profile voice logs tts` |
| `LENTO: ratio ... > 0.5. Poné WHISPER_MODEL=base en .env y docker compose up -d stt` | CPU floja para el modelo `small` | `WHISPER_MODEL=base` en `.env` y `docker compose --profile voice up -d stt` |
| El servidor se queda sin memoria al activarlas | Whisper + Piper suman RAM | Apagarlas: `docker compose --profile voice stop stt tts` (no afecta nada del bot) |
