#!/usr/bin/env bash
# Backup diario de la base de Jarvis. Lo corre cron en el servidor (docs/guia/01-puesta-en-marcha.md §6.2):
#
#   0 4 * * * $HOME/jarvis-estudio/scripts/backup.sh >> $HOME/backups/backup.log 2>&1
#
# Variables (todas opcionales; se pueden poner arriba en el crontab):
#   BACKUP_DIR            carpeta de los backups (default ~/backups)
#   BACKUP_MIN_BYTES      tamaño mínimo del .sql.gz para darlo por bueno (default 5000; subilo a
#                         la mitad de un backup normal después del primero)
#   BACKUP_KEEP_DAYS      días que se guardan (default 30)
#   BACKUP_AGE_RECIPIENT  clave pública de `age` (age1...): cifra el backup y en el servidor no
#                         queda nada en claro. La clave privada vive solo en la PC.
#   BACKUP_PING_URL       URL de un monitor tipo healthchecks.io: se avisa al terminar bien y
#                         a `<url>/fail` si algo falla (si no hay ping, el monitor avisa solo).
set -euo pipefail
umask 077

cd "$(dirname "$0")/.."
DIR="${BACKUP_DIR:-$HOME/backups}"
MIN="${BACKUP_MIN_BYTES:-5000}"
KEEP="${BACKUP_KEEP_DAYS:-30}"
FECHA="$(date +%F)"
TMP="$DIR/.jarvis-$FECHA.sql.gz.tmp"

ping() {
  if [ -n "${BACKUP_PING_URL:-}" ]; then
    curl -fsS -m 10 --retry 3 "${BACKUP_PING_URL}$1" >/dev/null || true
  fi
}
trap 'rm -f "$TMP"; ping /fail; echo "$(date -Is) backup FALLÓ" >&2' ERR

mkdir -p "$DIR"
docker compose exec -T postgres pg_dump -U jarvis --clean --if-exists jarvis | gzip > "$TMP"
gunzip -t "$TMP"  # el gzip se puede leer entero
SIZE="$(stat -c %s "$TMP")"
if [ "$SIZE" -lt "$MIN" ]; then
  echo "backup demasiado chico: $SIZE bytes (mínimo $MIN)" >&2
  false
fi

if [ -n "${BACKUP_AGE_RECIPIENT:-}" ]; then
  age -r "$BACKUP_AGE_RECIPIENT" -o "$DIR/jarvis-$FECHA.sql.gz.age" "$TMP"
  rm -f "$TMP"
else
  mv "$TMP" "$DIR/jarvis-$FECHA.sql.gz"
fi
find "$DIR" -name 'jarvis-*.sql.gz*' -mtime +"$KEEP" -delete
ping ""
echo "$(date -Is) backup OK ($SIZE bytes)"
