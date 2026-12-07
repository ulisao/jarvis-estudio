"""Backup diario de la base a Drive (pg_dump y Drive simulados)."""

import gzip
import io
from datetime import date
from pathlib import Path

import pytest

from core import backup, tasks

pytestmark = pytest.mark.django_db


class DriveFalso:
    def __init__(self, existentes=()):
        self.subidos = []
        self.papelera_ids = []
        self.archivos = [{"id": f"id-{n}", "name": n} for n in existentes]

    def raiz(self):
        return {"id": "raiz"}

    def carpeta(self, nombre, padre=None):
        assert nombre == "Backups" and padre == "raiz"
        return {"id": "backups"}

    def subir_archivo(self, ruta, padre, nombre=None):
        with gzip.open(ruta) as gz:
            self.subidos.append((nombre, gz.read()))
        self.archivos.append({"id": f"id-{nombre}", "name": nombre})
        return {"id": f"id-{nombre}", "webViewLink": f"https://drive.google.com/{nombre}"}

    def listar(self, padre):
        return list(self.archivos) + [{"id": "otro", "name": "notas.txt"}]

    def papelera(self, archivo_id):
        self.papelera_ids.append(archivo_id)

    def link(self, archivo):
        return archivo["webViewLink"]


class ProcFalso:
    def __init__(self, salida=b"", codigo=0, err=b""):
        self.stdout = io.BytesIO(salida)
        self.returncode = codigo
        self._err = err

    def communicate(self, timeout=None):
        return b"", self._err


@pytest.fixture
def postgres(settings, monkeypatch):
    monkeypatch.setattr(backup, "_db_conf", lambda: {"ENGINE": "django.db.backends.postgresql", "HOST": "postgres",
                                                     "PORT": 5432, "USER": "jarvis", "PASSWORD": "secreta", "NAME": "jarvis"})
    settings.BACKUP_MIN_BYTES = 10
    llamadas = []

    def popen(args, **kw):
        llamadas.append((args, kw["env"]["PGPASSWORD"]))
        return ProcFalso(b"-- PostgreSQL database dump\n" + b"INSERT INTO x VALUES (1);\n" * 200)

    monkeypatch.setattr(backup.subprocess, "Popen", popen)
    return llamadas


def test_backup_sube_y_rota(postgres, settings):
    settings.BACKUP_DRIVE_GUARDAR = 3
    viejos = [f"jarvis-2026-11-{d:02d}.sql.gz" for d in (1, 2, 3, 4)]
    drive = DriveFalso(viejos)
    res = backup.backup_a_drive(date(2026, 12, 6), drive=drive)
    assert res["nombre"] == "jarvis-2026-12-06.sql.gz" and res["link"].endswith("jarvis-2026-12-06.sql.gz")
    assert drive.subidos[0][1].startswith(b"-- PostgreSQL database dump")
    assert drive.papelera_ids == ["id-jarvis-2026-11-02.sql.gz", "id-jarvis-2026-11-01.sql.gz"]  # quedan 3
    args, clave = postgres[0]
    assert args[0] == "pg_dump" and "-h" in args and "postgres" in args and clave == "secreta"
    assert "secreta" not in " ".join(args)


def test_pg_dump_que_falla(postgres, monkeypatch):
    monkeypatch.setattr(backup.subprocess, "Popen", lambda args, **kw: ProcFalso(codigo=1, err=b"server version mismatch"))
    with pytest.raises(backup.BackupError, match="mismatch"):
        backup.backup_a_drive(drive=DriveFalso())


def test_backup_demasiado_chico(postgres, settings, monkeypatch):
    settings.BACKUP_MIN_BYTES = 10_000_000
    with pytest.raises(backup.BackupError, match="chico"):
        backup.backup_a_drive(drive=DriveFalso())


def test_sin_pg_dump(postgres, monkeypatch):
    def no_existe(*a, **kw):
        raise FileNotFoundError

    monkeypatch.setattr(backup.subprocess, "Popen", no_existe)
    with pytest.raises(backup.BackupError, match="docker compose build"):
        backup.backup_a_drive(drive=DriveFalso())


def test_sqlite_no_respalda(settings):
    with pytest.raises(backup.BackupError, match="Postgres"):
        backup.volcar(Path("/tmp/x.gz"))


def test_tarea_apagada_no_hace_nada(settings):
    settings.BACKUP_DRIVE_ACTIVO = False
    assert tasks.backup_drive() is None


def test_tarea_que_falla_avisa_y_falla(settings, monkeypatch):
    from core.contracts import registry
    from core.contracts.fakes import FakeNotifier

    settings.BACKUP_DRIVE_ACTIVO = True
    monkeypatch.setattr(backup, "backup_a_drive", lambda: (_ for _ in ()).throw(backup.BackupError("sin Drive")))
    fake = FakeNotifier()
    with registry.override("notifier", fake), pytest.raises(backup.BackupError):
        tasks.backup_drive()
    assert "Falló el backup" in fake.sent[0].text


def test_backup_en_el_beat():
    from core.settings import base

    entrada = base.CELERY_BEAT_SCHEDULE["backup_drive"]
    assert entrada["task"] == "core.tasks.backup_drive"
