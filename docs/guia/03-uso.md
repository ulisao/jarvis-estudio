# Uso diario de Jarvis

Cómo se usa una vez puesto en marcha ([01 — Puesta en marcha](01-puesta-en-marcha.md)). Si
algo no anda, [04 — Troubleshooting](04-troubleshooting.md); para entender el porqué de cada
cosa, [02 — Arquitectura](02-arquitectura.md).

- [Qué llega solo y cuándo](#qué-llega-solo-y-cuándo)
- [Comandos de Telegram](#comandos-de-telegram)
- [Botones](#botones)
- [Mensajes libres](#mensajes-libres)
- [`/armar` de punta a punta](#armar-de-punta-a-punta)
- [Django Admin como CRM](#django-admin-como-crm)
- [El widget de voz](#el-widget-de-voz)
- [Controlar el gasto](#controlar-el-gasto)
- [Actualizar el código](#actualizar-el-código)
- [Comandos útiles del día a día](#comandos-útiles-del-día-a-día)

Todo lo que Jarvis te manda va **solo a tu chat** de Telegram. Nunca le escribe ni llama a
un comercio, a un lead o a un cliente: "Contactar" es un estado en el CRM, el contacto lo
hacés vos a mano.

---

## Qué llega solo y cuándo

Horarios en **hora de Córdoba** (`America/Argentina/Cordoba`), definidos en
`CELERY_BEAT_SCHEDULE` de `core/settings/base.py`.

| Cuándo | Qué pasa | Qué ves en Telegram |
| --- | --- | --- |
| **Lunes a viernes 07:30** | Brief unificado: agenda de hoy (Notion + Google Calendar), vencimientos de la semana, top 3 de leads, llamadas para devolver y el gasto del mes | Un mensaje "☀️ Brief de leads y agenda — <día> <dd/mm>", silencioso, con botones por lead. Sábados y domingos no hay brief |
| **Domingos 02:00** | Prospección: busca en Google Places con todas las búsquedas activas, refresca leads de más de 30 días y chequea las webs | "🔎 Prospección semanal" con búsquedas, leads nuevos, refrescados, webs chequeadas y requests de Places que quedan |
| **Domingos 04:00** | Manda a Claude (Batch API) los leads en estado `nuevo` para puntuarlos de 0 a 100 | Nada |
| **Cada 30 minutos** | Cobra los batches de puntuación que hayan terminado y pasa esos leads a `sugerido` | Nada (los leads aparecen en el próximo brief) |
| **Todos los días 03:30** | Borra transcripciones y URLs de grabación de llamadas de más de 30 días (el resto del registro queda) | Nada |
| **Todos los días 03:45** | Borra de Cloudflare Pages los previews de más de 60 días | Nada |

Eventos que llegan cuando ocurren (no son horarios):

| Evento | Qué recibís |
| --- | --- |
| Alguien toca "hablar ahora" en el widget y deja sus datos | "🔴 Quiere hablar ahora: <nombre> (<negocio>)" **con sonido**, el teléfono y botones Llamar / WhatsApp / "Lo llamo después" |
| Alguien agenda una llamada en el widget | Un aviso silencioso con el pedido (y el evento "Llamar a ..." en tu Google Calendar) |
| Termina una llamada | "📞 Llamada terminada — <quién>" con duración, costo, resultado, resumen y (si hay) el link de la ficha |
| Tocás "Lo llamo después" | 2 horas más tarde: "⏰ Recordatorio: llamar a +<número>" |

El link "Ficha:" del resumen de llamada apunta a `PUBLIC_BASE_URL/admin/...`, y el admin **no** se
publica por el túnel (da 404): abrilo desde tu red o por túnel SSH (ver
[Django Admin](#django-admin-como-crm)).

---

## Comandos de Telegram

Solo te contestan a vos (el chat de `TELEGRAM_OWNER_CHAT_ID`); desde otro chat el bot no
responde nada. `/help` lista lo registrado.

| Comando | Qué hace | Ejemplo |
| --- | --- | --- |
| `/start` | Saludo | `/start` → "Hola Ulises, Jarvis está en línea. /help para ver comandos." |
| `/help` | Lista de comandos | `/help` |
| `/pendientes` | Leads en estado `contactar` (los que marcaste con ✅ Contactar), con teléfono, link a Maps y fecha | `/pendientes` |
| `/lead <texto>` | Busca leads por nombre (sin distinguir mayúsculas). Con un resultado muestra la ficha; con varios, botones para elegir (hasta 8, los de mayor score). También acepta un id | `/lead López`, `/lead 12` |
| `/nota <id> <texto>` | Agrega una nota al historial de un lead (el id sale de `/pendientes` y `/lead`; acepta `#12`) | `/nota 12 Pidió presupuesto de web para marzo` |
| `/gasto` | Gasto del mes por proveedor (Anthropic con detalle Haiku/Sonnet, Google Places con requests usados y restantes, Vapi), total contra USD 10 y qué está prendido o apagado | `/gasto` |
| `/buscar ahora` | Corre la prospección semanal ya. Pide confirmación (muestra cuántos requests de Places quedan) | `/buscar ahora` |
| `/llamadas` | Últimas 10 llamadas del asistente de voz, sección "Para devolver" y gasto y minutos de voz del mes | `/llamadas` |
| `/armar landing\|bot\|recepcionista <lead>` | Arma un borrador de la Fábrica para un lead (ver [`/armar` de punta a punta](#armar-de-punta-a-punta)) | `/armar landing Ferretería López`, `/armar bot #12` |

Notas:

- `/lead` y `/armar` buscan por **nombre del lead** con texto parcial. La búsqueda **distingue
  acentos**: `Juarez` no encuentra `Juárez`. Escribí el nombre con sus tildes o usá el id.
- `/armar` acepta alias: `web` = `landing`; `bot`, `bot_whatsapp` y `whatsapp` = bot de WhatsApp.
- `/buscar` sin `ahora` responde el uso: `Uso: /buscar ahora — ...`.

---

## Botones

### En el brief

Cada lead del "🎯 Top leads" trae tres botones:

| Botón | Qué hace |
| --- | --- |
| `n. ✅ Contactar` | Pasa el lead a estado `contactar` y deja una interacción. Aparece en `/pendientes`. **No se manda nada al comercio.** |
| `❌ Descartar` | Pasa a `descartado` |
| `⏰ En 7 días` | Pasa a `mas_tarde` con `next_action_at` a 7 días: vuelve a aparecer en el brief cuando venza |

Al tocar uno, el mensaje se edita y esa fila muestra el estado resultante. El resumen de 3
líneas de arriba se conserva (no se vuelve a gastar en el LLM). Los estados posteriores
(`contactado`, `reunion`, `cliente`) los cambiás a mano en el admin.

### En la ficha (`/lead`)

Los mismos tres (`✅ Contactar`, `❌ Descartar`, `⏰ En 7 días`) y, si el servicio sugerido es
armable, `🛠 Armar <servicio>` (lleva a la confirmación de `/armar` en un mensaje nuevo). La ficha
muestra estado, rubro y localidad, motivo del score, servicio sugerido, dirección, teléfono,
rating, resultado del chequeo de la web y las últimas 5 interacciones.

### En el aviso "quiere hablar ahora"

- `📞 Llamar`: abre una página de Jarvis (`/tg/llamar/...`) que dispara el marcador del
  teléfono (Telegram no permite `tel:` en botones). Solo aparece si `PUBLIC_BASE_URL` es https.
- `💬 WhatsApp`: abre `wa.me/<número>`.
- `⏰ Lo llamo después`: te avisa a las 2 horas y marca la llamada como "para devolver".

### En `/buscar ahora` y `/armar`

`✅ Sí, buscar` / `✖️ Cancelar` y `✅ Sí, armar` / `✖️ Cancelar`. Cancelar no gasta nada.

### Llamadas "para devolver": limitación conocida

Una llamada marcada como pendiente de devolver (`callback_pendiente`) aparece en "📌 Para
devolver" del brief y de `/llamadas` **hasta que la limpies a mano**: hoy no hay botón ni
comando que la marque como resuelta, y en el admin las llamadas son de solo lectura. Para
resolverla:

```bash
docker compose exec web python manage.py shell -c "from apps.voice.models import Call; Call.objects.filter(pk=<id>).update(callback_pendiente=False)"
```

El `<id>` es el de la llamada en `/admin/voice/call/`. (Para resolver todas:
`Call.objects.filter(callback_pendiente=True).update(callback_pendiente=False)`.)

---

## Mensajes libres

Cualquier texto que no empiece con `/` lo lee Claude Haiku (una llamada corta, centavos) y lo
clasifica en una intención. **Solo texto:** un audio o nota de voz recibe `🔇 La voz está
desactivada por ahora. Escribime el mensaje como texto.`

| Intención | Cuándo | Ejemplo | Qué hace |
| --- | --- | --- | --- |
| `recordatorio` | Algo para hacer o recordar, con o sin fecha (resuelve "el jueves", "mañana") | `recordame entregar el TP de Sistemas el jueves` | Crea una página en **Notion → "Compromisos y agenda"** y confirma: `⏰ Anotado en Compromisos y agenda: «...» — jueves 01/10` |
| `idea` | Una idea para guardar | `idea: una plantilla de landing para gimnasios` | Crea una página en **Notion → "Ideas"**: `💡 Anotado en Ideas: «...»` |
| `nota_lead` | Una nota sobre un comercio/lead | `hablé con la ferretería López, quiere web` | Si hay **un** lead que coincide, guarda la nota en su historial (`📝 Nota guardada en ... (#id)`). Con varios, te ofrece botones para elegir (la nota espera 1 hora); sin coincidencia, te sugiere `/lead` |
| `pregunta` | Consulta sobre tu agenda, vencimientos, leads o llamadas | `¿qué tengo hoy?`, `¿qué vence esta semana?` | Claude responde (máx. ~6 líneas) con lo de Notion y Calendar, tus leads y las llamadas por devolver. Si no le alcanza el contexto, lo dice |
| `otro` | Cualquier otra cosa | `gracias` | `🤔 No entendí qué querés que haga. Puedo anotar recordatorios e ideas, ...` |

Detalles:

- **Los recordatorios van a "Compromisos y agenda", no a "Académico".** "Académico" solo lo lee el
  brief. Es una decisión abierta y documentada (`docs/decisiones.md`, `[4.Q]`).
- Un recordatorio con solo el día se guarda como evento de todo el día; con hora, a esa hora
  (hora de Córdoba). La base de Notion necesita una propiedad de fecha con el nombre configurado
  en `prop_fecha` (si no la tiene, la fecha va como primera línea de las notas).
- Jarvis solo **crea** páginas en Notion: nunca edita ni borra. Para corregir un recordatorio,
  hacelo en Notion.
- Si Notion falla, el bot te muestra el error (`⚠️ No pude anotarlo en ...`) y no reintenta.
- Sin presupuesto de IA: `💸 Se agotó el presupuesto de IA del mes ... Usá los comandos (/help).`
- El mensaje libre se procesa **dentro del request del webhook** (contenedor `web`); si la IA tarda
  más de 30 segundos gunicorn corta el proceso (ver [04](04-troubleshooting.md#el-texto-libre-no-responde-o-tarda)).

---

## `/armar` de punta a punta

La Fábrica genera el contenido de un servicio para un lead y lo compila. **Nada se le manda al
cliente**: el resultado es solo para vos.

1. `/armar landing <lead>` (o `bot` / `recepcionista`). `<lead>` es un id (`12` o `#12`) o texto
   del nombre. Si hay varios resultados te muestra botones para elegir (hasta 8). También podés
   arrancar desde la ficha de `/lead` con `🛠 Armar ...`.
2. Te muestra la **confirmación de costo**: qué se va a armar, para quién, costo estimado
   (landing ~USD 0,05; bot y recepcionista ~USD 0,04; hasta el doble si reintenta), el gasto del
   mes y el modelo: Sonnet normal, o Haiku "económico" (aviso `⚠️ Sonnet está cortado por
   presupuesto...`) si Sonnet no tiene presupuesto. Sin presupuesto para ninguno, no aparece el
   botón. Tocá `✅ Sí, armar`.
3. El mensaje pasa a `⏳ Armando ... Te aviso cuando esté (tarda unos minutos)`. (El doble tap
   está protegido: `Ya lo estoy armando`.)
4. Cuando termina te llega un mensaje `✅ Borrador de ... listo · borrador #N` con:
   - **Landing:** `🔗 Preview: https://...pages.dev`. Un sitio de vista previa en Cloudflare Pages
     (con `noindex`, que se borra solo a los 60 días).
   - **Bot y recepcionista:** no suben nada. Te dice `📦 El JSON quedó en el servidor: <ruta>`.
   - Los campos **`[COMPLETAR]`**: `✏️ Campos [COMPLETAR] (N)` con la ruta de cada uno.
   - `🔒 No se mandó nada al cliente. Revisalo antes de mandarlo.`
5. Si algo falló verás `Sin preview: <error>`; ver [04](04-troubleshooting.md#armar-falla).

### Qué hacer con los `[COMPLETAR]`

Claude solo escribe lo que está en la ficha del lead. Todo dato que no está (premios,
certificaciones, un teléfono que falta...) o un campo requerido que omitió queda como el texto
`[COMPLETAR]`. Tenés que reemplazarlos **antes** de entregar: el borrador no se regenera con
tus cambios. Cómo:

- Landing: el contenido está en `builds/<lead>-<fecha>/content.json` (en la carpeta del repo del
  servidor). **No hay un comando para recompilar** con tus cambios. Lo más simple: enriquecé la
  ficha del lead (con `/nota` o en el admin) y pedí un `/armar` nuevo para que Claude tenga más
  datos (cuesta otra vez). Alternativa manual: editá `content.json` y corré `npm run build` en esa
  carpeta con Node instalado (por ejemplo en tu PC), y subí `out/` vos mismo.
- Bot y recepcionista: la carpeta `builds/<lead>-<fecha>/` tiene `content.json` y `dist/flow.json`
  / `dist/assistant.json` (la ruta exacta te la da el mensaje). Cada plantilla tiene un
  `README.md` en `templates_repo/<plantilla>/` con cómo importarla (n8n / Vapi).

### El "Deliverable" en el admin

Cada `/armar` crea un registro en **Deliverables** (`/admin/factory/deliverable/`). Columnas útiles:
`lead_id`, `kind`, `estado`, "Preview" (link al preview, o la ruta del build si no hay),
`[COMPLETAR]` (cuántos quedaron), `modelo_economico` (¿lo generó Haiku?). Dentro del registro (solo
lectura) ves `content` (el JSON generado), `pendientes` (rutas con `[COMPLETAR]`), `build_path`,
`pages_project`, `modelo` y `error`. Lo único que editás es `estado`: acciones "Marcar como
borrador / enviado / aprobado / descartado" para llevar el control de tus entregas.

> El mensaje de Telegram dice "bajalo desde el admin", pero el admin **no tiene botón de
> descarga**: muestra la ruta (`build_path`) y el `content`. El archivo está en la carpeta
> `builds/` del repo en el servidor (por ejemplo `scp usuario@servidor:jarvis-estudio/builds/...`).
> Los archivos los crea el contenedor como `root`; son legibles pero para borrarlos vas a
> necesitar `sudo`.

`builds/` no se limpia sola (solo se borran los previews de Cloudflare). Cada build trae su
propio `node_modules` (el `npm ci` corre adentro): revisá el espacio de vez en cuando y borrá
builds viejos que ya no uses.

---

## Django Admin como CRM

Se abre en `http://127.0.0.1:8000/admin/` **desde el servidor o por túnel SSH**
(`ssh -L 8000:127.0.0.1:8000 usuario@servidor`). Por el túnel de Cloudflare da 404 a propósito.
Los nombres de sección son los que muestra Django; las URLs son fijas:

| Sección | URL | Para qué |
| --- | --- | --- |
| **Leads** | `/admin/leads/lead/` | El CRM. Ordenado por score. Filtros: estado, rubro, localidad, score (alto 70–100 / medio 40–69 / bajo 0–39 / sin puntuar), origen, servicio sugerido. Búsqueda por nombre, teléfono, dirección, web o `place_id`. Acción **"Marcar descartado"**. Historial de interacciones editable en la misma ficha. Acá pasás leads a `contactado`, `reunion` o `cliente` |
| **búsquedas (Places)** | `/admin/leads/searchtarget/` | Las 48 combinaciones rubro × localidad que recorre la prospección. Tildá `activo` para prender/apagar (o las acciones Activar/Desactivar). Podés agregar rubros y localidades nuevos. Muestra la última corrida y cuántos resultados trajo |
| **interacciones** | `/admin/leads/interaction/` | Todo el historial (notas, estados, llamadas, callbacks) de todos los leads |
| **fuentes de Notion** | `/admin/personal/notionsource/` | Bases de Notion que lee/escribe Jarvis: `database_id`, nombres de propiedades, `estados_hechos`, `activo`, `escribible`, `orden`. Guardar limpia la caché de Notion. Acción **"Vaciar la caché de Notion (releer en el próximo mensaje)"**: usala si cambiaste algo en Notion y no lo ves en el brief |
| **credencial de Google Calendar** | `/admin/personal/googlecredential/` | Solo para ver si hay credencial autorizada y cuándo vence el access token (se da de alta con `google_calendar_auth`) |
| **llamadas** | `/admin/voice/call/` | Llamadas del asistente de voz (solo lectura): resultado, duración, costo, resumen, `callback_pendiente`, `lead_id` |
| **asistentes de Vapi** | `/admin/voice/vapiassistant/` | El asistente sincronizado (id de Vapi y fecha de sync) |
| **Deliverables** | `/admin/factory/deliverable/` | Los borradores de `/armar` (arriba) |
| **batches de puntuación** | `/admin/llm/scorebatch/` | Lotes enviados a Claude para puntuar: `abierto` / `cerrado` / `fallido` (solo lectura) |
| **gastos de API** | `/admin/costs/apicost/` | Una fila por gasto (fecha, proveedor, concepto, USD, metadata). Solo lectura. Filtros por proveedor y fecha |

Tips:

- Un lead nuevo a mano: **Leads → Añadir** (poné el origen en `manual`: el default es `places`). Las llamadas de voz también crean leads
  (origen `voz`, estado `contactar`).
- Para que un lead salga del brief sin descartarlo, pasalo a `contactado`: el brief solo trae `sugerido`
  y `mas_tarde` vencidos.
- Para afinar qué leads te interesan hay que editar el prompt `apps/llm/prompts/score_lead.md`
  (subiendo `version`); ver [02](02-arquitectura.md#45-appsllm--claude).

---

## El widget de voz

**Lo que ve el cliente** (en la web del estudio): un botón flotante "Hablar con el asistente" y el
aviso "Asistente automático · la conversación puede quedar grabada". Al tocarlo, el navegador pide el
micrófono y la conversación va directo navegador ↔ Vapi (Jarvis no ve el audio). El asistente se
presenta, avisa que la llamada puede quedar grabada y puede: ofrecer horarios libres, agendar una
llamada tuya con el cliente, o avisarte que quiere hablar ahora. Una llamada dura como máximo 5
minutos (y 20 s de silencio la corta).

Si no hay servicio (voz cortada por presupuesto o sin configurar) el botón se reemplaza por
"Escribinos por WhatsApp" (link de `VOICE_WHATSAPP_URL`); si tampoco hay link, no aparece nada.

**Lo que recibís vos:** el aviso urgente con sonido si pide hablar ahora, el aviso de "callback
agendado" (y el evento en tu calendario), el resumen al terminar la llamada, el registro de la
llamada en el admin (`/admin/voice/call/`) y, si dejó teléfono, el lead asociado o creado. Las
llamadas para devolver salen en el brief y en `/llamadas`. Las transcripciones se borran a los 30
días.

Para probar sin la web del estudio: `https://jarvis.<tu-dominio>/voice/widget/demo.html`. Para cambiar
qué dice o hace el asistente: editá `apps/voice/prompts/assistant_system.md` o
`apps/voice/assistant.json` y corré `docker compose run --rm web python manage.py sync_vapi_assistant`.
Para apagar el widget: sacá el `<script>` de la web (o dejá que el presupuesto lo corte solo a los USD 9).

---

## Controlar el gasto

Tope de USD 10/mes, a las 9 se apagan cosas (ver [02, sección 2.2](02-arquitectura.md#22-guard-de-presupuesto-corecosts)):

| Gasto del mes | Qué queda prendido |
| --- | --- |
| Menos de USD 9 | Todo |
| Desde USD 9 | Apagados voz (Vapi), Sonnet (`/armar` usa Haiku "económico") y Places. Sigue Haiku |
| USD 10 | Apagado todo lo que usa IA |

Dónde mirarlo:

- **`/gasto`** en Telegram: por proveedor, total, porcentaje y estado (`✅ Todo prendido. Quedan USD ...`,
  `⚠️ Pasaste el corte ...` o `⛔ Llegaste al presupuesto ...`).
- **Última línea del brief:** `💰 Gasto del mes: USD X de 10,00`.
- **Admin → gastos de API** (`/admin/costs/apicost/`): el detalle fila por fila.
- **`/llamadas`**: gasto y minutos de voz del mes.
- **Afuera de Jarvis:** el spend limit de Anthropic, las alertas de facturación de Google y el
  panel de Vapi. Son la red de seguridad si el contador local fallara (no es atómico entre procesos).

El "mes" es el mes calendario en hora de Córdoba: el 1° arranca en cero.

---

## Actualizar el código

El repo está montado en `/app` dentro de `web`, `worker` y `beat`: un `git pull` ya deja el
código nuevo a la vista. Solo hace falta que Python lo vuelva a cargar.

```bash
cd jarvis-estudio
git pull                                   # (rama integracion, o main si ya la mergeaste)
docker compose restart web worker beat     # reinicia: recarga el código
```

Detalles:

- **Migraciones nuevas:** se aplican solas, `web` corre `migrate --noinput` cada vez que arranca.
  Reiniciá `web` (el `restart` de arriba alcanza) y mirá `docker compose logs --tail 30 web`.
- **Rebuild** (`docker compose build && docker compose up -d`) **solo** si cambió `requirements.txt`
  o el `Dockerfile`. Si no estás seguro: `git diff --stat ORIG_HEAD HEAD -- requirements.txt Dockerfile`
  después del pull (vacío = no hace falta).
- **Cambió `.env` o `docker-compose.yml`:** `docker compose up -d` (un `restart` no relee el `.env`).
- **Cambió `JARVIS_PORTS`** (`core/settings/base.py`): reiniciar todo, porque las implementaciones se
  cachean por proceso.
- **Cambió el servidor Node** (`apps/factory/node_builder/server.mjs`): `docker compose restart builder`.
  Las plantillas (`templates_repo/`) no necesitan reinicio: se copian en cada `/armar`.
- **Cambió `assistant.json` o el prompt de voz:** `docker compose run --rm web python manage.py sync_vapi_assistant`.
- Si `git pull` se queja de cambios locales, no uses `git reset --hard`: guardá o descartá lo tuyo
  (`git status`) y volvé a intentar. El `.env` está ignorado por git, no se pisa.
- Sin GitHub en el servidor: copiá los archivos cambiados con `rsync` y hacé el mismo `restart`.

---

## Comandos útiles del día a día

Todos desde la carpeta del repo en el servidor.

```bash
docker compose ps                              # estado de los contenedores
docker compose logs -f web                     # log en vivo del servicio (Ctrl+C para salir)
docker compose logs --tail 100 worker          # últimas 100 líneas
docker compose logs -f beat                    # ver qué tarea programada se encola y cuándo
docker compose restart worker                  # reiniciar un solo servicio
docker compose up -d                           # aplicar cambios de .env/compose
docker compose exec web python manage.py shell # consola de Django con el sistema real
docker compose exec worker celery -A core inspect active   # tareas de Celery corriendo ahora
docker compose run --rm web python manage.py createsuperuser
docker compose run --rm --no-deps web pytest   # tests (no tocan nada real)
```

Ver el servicio y los logs con `--profile tunnel` o `--profile voice` si esos servicios no están
en `COMPOSE_PROFILES`: por ejemplo `docker compose --profile tunnel logs -f cloudflared`.

Disparar cosas a mano (gastan como si fueran reales, con tus claves):

```bash
# brief ahora
docker compose exec web python manage.py shell -c "from apps.bot.tasks import daily_brief; daily_brief()"
# puntuar leads nuevos ahora
docker compose exec web python manage.py shell -c "from apps.llm.tasks import score_pending; print(score_pending())"
# ¿alguna pieza está usando datos de mentira (fakes)?
docker compose exec web python manage.py shell -c "from core.contracts import registry; print({p: registry.is_fake(p) for p in ('notifier','lead_repository','llm_client','call_log','personal_context','personal_writer','service_builder','calendar')})"
# gasto del mes
docker compose exec web python manage.py shell -c "from core import costs; print(costs.month_total(), dict(costs.month_by_provider()))"
```

Para prospectar ya, en Telegram usá `/buscar ahora` (es lo mismo que la tarea del domingo).
