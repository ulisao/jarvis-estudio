# Jarvis en Oracle Cloud (Always Free)

Paso a paso para pasar Jarvis de la PC de desarrollo a una máquina gratis de Oracle Cloud.
Decisión del 2026-10-21 (ver `docs/CONTEXTO.md`). Reemplaza la elección de proveedor de la
[sección 1.2 de la puesta en marcha](01-puesta-en-marcha.md#12-el-vps-elegido); lo demás de esa
guía sigue valiendo.

**Qué vas a tener al final:** una máquina ARM (Ampere) con Ubuntu 24.04 y Docker, corriendo
Jarvis las 24 h con los mismos datos que tenés hoy en la PC. Costo: USD 0 en Oracle; solo pagás
las APIs (`core.costs`).

> La consola de Oracle cambia de diseño seguido. Si un nombre de menú no coincide, buscalo con
> la lupa de arriba (por ejemplo "Instances" o "Budgets").

---

## 0. Antes de empezar

- Tarjeta de crédito o débito a tu nombre (Oracle cobra y devuelve un monto chico para verificar).
- La PC de desarrollo prendida, con Jarvis andando (de ahí salen el `.env` y la base).
- Git Bash en Windows (los comandos de abajo son para Git Bash, no para PowerShell).
- Unos 60–90 minutos.

## 1. Crear la cuenta

1. Entrá a https://www.oracle.com/cloud/free/ → **Start for free**.
2. Completá los datos. **Home region:** elegí **Brazil East (São Paulo)**. Es la más cercana y
   **no se puede cambiar después**: las máquinas gratis solo se crean en la home region.
3. Verificá la tarjeta y esperá el mail de "cuenta lista" (a veces tarda hasta un rato).

## 2. Pasar la cuenta a Pay As You Go (recomendado)

Las máquinas de las cuentas solo-gratis que Oracle considera **inactivas** (poco CPU, red y
memoria durante 7 días) pueden ser recuperadas, es decir, apagadas. Jarvis usa poco CPU casi
todo el día, así que está en riesgo. Con **Pay As You Go** eso no pasa, y **lo que está dentro
del cupo gratis sigue costando USD 0**.

1. Menú ☰ → **Billing & Cost Management** → **Upgrade and Manage Payment** → **Upgrade to Pay As You Go**.
2. Ahora el seguro contra sorpresas: ☰ → **Billing & Cost Management** → **Budgets** →
   **Create Budget**: monto **USD 1**, alerta al **100 %** (actual spend) a tu mail. Si alguna
   vez llega ese mail, algo quedó fuera del cupo gratis: revisalo.

> Regla de oro: en esta cuenta creá **solo** lo de esta guía. Todo lo que diga "Always Free
> eligible" es gratis; lo que no, se cobra.

## 3. Crear la clave SSH (en tu PC)

En Git Bash:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/oracle_ulisao -C "ulisao-oracle"
cat ~/.ssh/oracle_ulisao.pub      # esto es lo que se pega en Oracle
```

Poné una **frase de paso** (si te roban la PC, la clave sola no alcanza para entrar al servidor) y
cargala una vez por sesión con `eval "$(ssh-agent -s)" && ssh-add ~/.ssh/oracle_ulisao`. Si ya la
creaste sin frase: `ssh-keygen -p -f ~/.ssh/oracle_ulisao` le agrega una. La clave privada
(`oracle_ulisao`, sin `.pub`) **no se comparte nunca**.

## 4. Crear la máquina

☰ → **Compute** → **Instances** → **Create instance**.

| Campo | Qué poner |
| --- | --- |
| Name | `ulisao` |
| Image | **Change image** → **Canonical Ubuntu** → **24.04** (la variante que diga aarch64/ARM aparece sola al elegir Ampere) |
| Shape | **Change shape** → **Ampere** → **VM.Standard.A1.Flex** → **2 OCPU** y **12 GB** de memoria. Tiene que decir **Always Free-eligible** |
| Networking | Dejá que cree una **VCN nueva** con **subred pública** y **Assign a public IPv4 address** activado |
| Add SSH keys | **Paste public keys** → pegá lo que mostró el `cat` del paso 3 |
| Boot volume | Dejá el tamaño por defecto (~47 GB; el cupo gratis llega a 200 GB) |

**Create**. Cuando el estado pase a **Running**, copiá la **Public IP address**.

**Si falla con "Out of capacity" / "Out of host capacity":** es lo más común con Ampere. No es
un error tuyo: no hay lugar libre en ese momento. Probá, en este orden:

1. Otro **Availability domain** en la sección Placement (si la región tiene más de uno).
2. Menos recursos: **1 OCPU y 6 GB** (Jarvis anda igual; después se puede agrandar con la
   máquina apagada desde **Edit → Shape**).
3. Reintentar más tarde (de madrugada suele haber lugar).

**No abras puertos** en la Security List ni en el firewall: Jarvis sale a internet por el túnel
de Cloudflare y no recibe conexiones directas. Solo hace falta SSH (puerto 22, ya viene abierto).
Si tu IP de casa es fija, cerralo a esa IP: **Networking → Virtual cloud networks → la VCN →
Security Lists → Default** → editá la regla de ingreso del puerto 22 y cambiá el Source CIDR
`0.0.0.0/0` por `<tu IP>/32`. Si cambia seguido, dejalo abierto: SSH queda solo con clave y
fail2ban (sección 5).

## 5. Entrar y preparar Ubuntu

Desde Git Bash (cambiá `<IP>` por la IP pública):

```bash
ssh -i ~/.ssh/oracle_ulisao ubuntu@<IP>
```

Ya adentro del servidor:

```bash
sudo apt update && sudo apt -y upgrade
sudo apt -y install git curl
curl -fsSL https://get.docker.com | sudo sh          # instalador oficial de Docker
sudo usermod -aG docker ubuntu
sudo tee /etc/docker/daemon.json >/dev/null <<'EOF'
{ "log-driver": "json-file", "log-opts": { "max-size": "10m", "max-file": "3" } }
EOF
sudo systemctl enable --now docker && sudo systemctl restart docker
sudo timedatectl set-timezone America/Argentina/Cordoba
exit
```

Volvé a entrar (para que tome el grupo `docker`) y verificá:

```bash
ssh -i ~/.ssh/oracle_ulisao ubuntu@<IP>
docker compose version        # 2.20 o más nuevo
```

Después, cerrá lo básico del servidor (una vez):

```bash
# SSH solo con clave y sin root
sudo tee /etc/ssh/sshd_config.d/99-ulisao.conf >/dev/null <<'EOF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
EOF
sudo sshd -t && sudo systemctl restart ssh
# bloquea por un rato las IPs que prueban contraseñas (la jaula de sshd viene prendida)
sudo apt -y install fail2ban
# parches de seguridad solos, con reinicio a las 05:00 si hace falta (los contenedores vuelven solos)
sudo apt -y install unattended-upgrades
sudo tee /etc/apt/apt.conf.d/52ulisao >/dev/null <<'EOF'
Unattended-Upgrade::Automatic-Reboot "true";
Unattended-Upgrade::Automatic-Reboot-Time "05:00";
EOF
sudo dpkg-reconfigure -f noninteractive unattended-upgrades
```

**Antes de cerrar la sesión**, abrí otra terminal y probá que entrás con la clave
(`ssh -i ~/.ssh/oracle_ulisao ubuntu@<IP>`): si algo quedó mal, la sesión abierta sirve para
arreglarlo.

## 6. Traer el código (el repo es privado)

Se usa una **deploy key**: una clave que solo puede leer este repo.

En el servidor:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/github_jarvis -N "" -C "ulisao-oracle-deploy"
cat ~/.ssh/github_jarvis.pub
cat >> ~/.ssh/config <<'EOF'
Host github.com
  IdentityFile ~/.ssh/github_jarvis
  IdentitiesOnly yes
EOF
```

En GitHub: repo `ulisao/jarvis-estudio` → **Settings** → **Deploy keys** → **Add deploy key** →
título `oracle-ulisao`, pegá la clave, **sin** "Allow write access" → **Add key**.

De vuelta en el servidor:

```bash
git clone -b integracion git@github.com:ulisao/jarvis-estudio.git
cd jarvis-estudio
```

(Si pregunta "Are you sure you want to continue connecting", respondé `yes`.)

## 7. Llevar el `.env` y la base desde la PC

En **la PC**, en Git Bash, desde la carpeta del repo:

```bash
# 1. Backup de la base (leads, consultas, fuentes de Notion, gastos)
docker compose exec -T postgres pg_dump -U jarvis --clean --if-exists jarvis | gzip > jarvis-mudanza.sql.gz

# 2. Copiar el .env y el backup al servidor
scp -i ~/.ssh/oracle_ulisao .env ubuntu@<IP>:~/jarvis-estudio/.env
scp -i ~/.ssh/oracle_ulisao jarvis-mudanza.sql.gz ubuntu@<IP>:~/
```

En **el servidor**, editá el `.env` (`nano ~/jarvis-estudio/.env`) y cambiá o agregá:

```
DJANGO_SETTINGS_MODULE=core.settings.prod
DJANGO_SECRET_KEY=<nueva, ver abajo>
COMPOSE_PROFILES=tunnel
```

Para generar la clave: `python3 -c "import secrets; print(secrets.token_urlsafe(50))"`.
El `.env` tiene todas las claves: dejalo legible solo para vos con `chmod 600 ~/jarvis-estudio/.env`.
Cambiar `DJANGO_SECRET_KEY` está bien **mientras Google Calendar no esté autorizado** (hoy no
lo está); después de autorizarlo, la clave ya no se toca.

**No cambies `POSTGRES_PASSWORD`** respecto de la PC: así el backup restaura sin vueltas.

## 8. Mudanza: apagar la PC y prender el servidor

El orden importa: con el mismo token de túnel, si los dos están prendidos Cloudflare reparte el
tráfico entre la PC y el servidor, y además saldrían dos briefs.

1. **En la PC:** `docker compose down` (sin `-v`: no borra nada).
2. **En el servidor**, desde `~/jarvis-estudio`:
   ```bash
   docker compose build
   docker compose up -d postgres redis
   docker compose ps                     # esperá a que postgres diga "healthy"
   gunzip -c ~/jarvis-mudanza.sql.gz | docker compose exec -T postgres psql -U jarvis -d jarvis
   docker compose up -d                  # web corre migrate al arrancar
   docker compose run --rm web python manage.py set_telegram_webhook --drop-pending
   ```
3. Verificá:
   - `docker compose ps`: todo `running` / `healthy` (incluido `cloudflared`).
   - Desde los datos del celular: `https://jarvis.friese.com.ar/healthz` → `{"status": "ok"}`.
   - En Telegram: `/start` y `/gasto` responden.
   - Una consulta desde https://estudiobaretta.com.ar llega por Telegram y después el plan.

**Si algo sale mal:** `docker compose down` en el servidor y `docker compose up -d` en la PC: la
PC sigue teniendo todo como estaba.

## 9. Después de mudarte

- **Backups:** `scripts/backup.sh` por cron, cifrado con `age` y con aviso a un monitor; ver la
  [sección 6.2 de la puesta en marcha](01-puesta-en-marcha.md#62-backup-de-la-base). Traé las
  copias a tu PC una vez por semana y hacé el simulacro de restauración una vez por mes (6.3).
- **Actualizar el código** (cuando haya cambios en `integracion`):
  ```bash
  cd ~/jarvis-estudio && git pull && docker compose up -d --build
  ```
- **Una vez por mes, imágenes al día** (parches de Postgres, Redis, cloudflared y la base de Python):
  ```bash
  cd ~/jarvis-estudio && docker compose pull && docker compose build --pull && docker compose up -d
  ```
  Y `docker image prune -f` para no llenar el disco con las viejas.
- **Google Places:** cuando destrabes la facturación, restringí la clave a la IP pública de esta
  máquina.
- **Token de Cloudflare Pages:** se puede restringir a esa misma IP.
- **No borres** la VCN ni el boot volume desde la consola: borrarlos borra el servidor.
- Si te llega el mail del budget de USD 1, revisá **Billing → Cost Analysis** para ver qué se cobró.

## 10. Cloudflare y Telegram: lo que filtra antes de llegar a Jarvis

Todo esto se hace en el dashboard (Jarvis no se entera): es la primera capa, antes del secreto del
webhook, los topes y el bloqueo de `/admin`.

1. **El webhook de Telegram solo desde Telegram.** Cloudflare → `friese.com.ar` → **Security → WAF →
   Custom rules → Create rule**, nombre `tg-solo-telegram`, **Edit expression**:
   ```
   (http.host eq "jarvis.friese.com.ar" and http.request.method eq "POST" and starts_with(http.request.uri.path, "/tg/") and not ip.src in {149.154.160.0/20 91.108.4.0/22})
   ```
   Acción **Block**. Son los rangos que publica Telegram para los webhooks; revisalos si algún día
   el bot deja de recibir mensajes. Los `GET /tg/llamar/...` (el botón "Llamar") siguen andando.
2. **Freno a las consultas de la web.** **Security → WAF → Rate limiting rules → Create rule**
   (el plan Free trae una): si `URI Path` empieza con `/api/ulisao/` y `Method` es `POST`, más de
   **5 requests en 10 segundos por IP** → **Block** por 10 segundos. Jarvis igual tiene su límite
   por hora y su tope diario; esto corta el spam antes.
3. **Turnstile (recomendado, a futuro):** el chat de la web no tiene captcha. Si llega spam igual,
   el paso siguiente es Cloudflare Turnstile (gratis, invisible): un widget en `sitio/` y una
   verificación en `POST /api/ulisao/consultas/`. Está anotado en `PENDIENTES_ULISES.md`.
4. **El bot no entra a grupos.** En Telegram, `@BotFather` → `/setjoingroups` → elegí el bot →
   **Disable**. Jarvis ya ignora todo lo que no sea tu chat privado, pero así nadie lo puede sumar
   a un grupo.
