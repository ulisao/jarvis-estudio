"""Backup diario de la base a Google Drive (2026-12).

Corre en el worker (beat 04:20) sin tocar el servidor: `pg_dump` contra el Postgres del compose,
comprimido con gzip, verificado (que se pueda leer entero y que no sea sospechosamente chico) y
subido a `<DRIVE_CARPETA_RAIZ>/Backups/jarvis-AAAA-MM-DD.sql.gz`. En Drive quedan los últimos
`BACKUP_DRIVE_GUARDAR` (los anteriores van a la papelera de Drive, que se vacía sola a los 30 días).

Si algo falla, la tarea falla: queda en rojo en la pantalla Sistema del panel y llega un aviso.
`scripts/backup.sh` (cron en el servidor, backup local) sigue sirviendo: son dos copias distintas.

Restaurar: bajar el .sql.gz de Drive y
    gunzip -c jarvis-AAAA-MM-DD.sql.gz | docker compose exec -T postgres psql -U jarvis jarvis
"""

from __future__ import annotations

import gzip
import logging
import os
import subprocess
import tempfile
from datetime import date
from pathlib import Path

from django.conf import settings

log = logging.getLogger(__name__)

CARPETA = "Backups"
PREFIJO = "jarvis-"


class BackupError(RuntimeError):
    pass


def _db_conf() -> dict:
    return dict(settings.DATABASES["default"])


def _pg_env() -> tuple[list[str], dict[str, str]]:
    db = _db_conf()
    if "postgresql" not in db.get("ENGINE", ""):
        raise BackupError("la base no es Postgres: no hay nada que respaldar con pg_dump")
    args = ["pg_dump", "--clean", "--if-exists", "--no-owner",
            "-h", str(db.get("HOST") or "localhost"), "-p", str(db.get("PORT") or 5432),
            "-U", str(db.get("USER") or "jarvis"), str(db.get("NAME") or "jarvis")]
    env = {**os.environ, "PGPASSWORD": str(db.get("PASSWORD") or "")}
    return args, env


def volcar(destino: Path) -> int:
    """`pg_dump | gzip` a `destino`. Devuelve los bytes del .gz. Verifica que se pueda leer."""
    args, env = _pg_env()
    try:
        with gzip.open(destino, "wb") as gz:
            proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
            assert proc.stdout is not None
            for bloque in iter(lambda: proc.stdout.read(1024 * 1024), b""):
                gz.write(bloque)
            _, err = proc.communicate(timeout=600)
    except FileNotFoundError:
        raise BackupError("falta pg_dump en la imagen (docker compose build)") from None
    if proc.returncode != 0:
        raise BackupError(f"pg_dump falló: {err.decode(errors='replace').strip()[:300]}")
    with gzip.open(destino, "rb") as gz:  # se puede leer entero
        while gz.read(1024 * 1024):
            pass
    tam = destino.stat().st_size
    minimo = int(getattr(settings, "BACKUP_MIN_BYTES", 5000))
    if tam < minimo:
        raise BackupError(f"backup demasiado chico: {tam} bytes (mínimo {minimo})")
    return tam


def backup_a_drive(hoy: date | None = None, drive=None) -> dict:
    """Hace el backup y lo sube. Devuelve `{"nombre", "bytes", "link", "borrados"}`."""
    from apps.marketing import drive as gdrive

    if drive is None:
        if not gdrive.configurado():
            raise BackupError("Google Drive no está autorizado (manage.py google_calendar_auth)")
        drive = gdrive.Drive()
    hoy = hoy or date.today()
    nombre = f"{PREFIJO}{hoy:%Y-%m-%d}.sql.gz"
    with tempfile.TemporaryDirectory() as tmp:
        ruta = Path(tmp) / nombre
        tam = volcar(ruta)
        carpeta = drive.carpeta(CARPETA, drive.raiz()["id"])
        subido = drive.subir_archivo(ruta, carpeta["id"], nombre)
    guardar = max(1, int(getattr(settings, "BACKUP_DRIVE_GUARDAR", 14)))
    backups = sorted((f for f in drive.listar(carpeta["id"]) if str(f.get("name", "")).startswith(PREFIJO)),
                     key=lambda f: f["name"], reverse=True)
    borrados = 0
    for viejo in backups[guardar:]:
        drive.papelera(viejo["id"])
        borrados += 1
    log.info("backup: %s (%d bytes) subido a Drive; %d viejos a la papelera", nombre, tam, borrados)
    return {"nombre": nombre, "bytes": tam, "link": drive.link(subido), "borrados": borrados}
