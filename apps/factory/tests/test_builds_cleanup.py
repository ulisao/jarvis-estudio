"""Limpieza de `builds/` (3.F5): `node_modules` tras cada build y purge de carpetas viejas."""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

import pytest
from django.utils import timezone

from apps.factory import builder as builder_mod
from apps.factory.builder import TemplateServiceBuilder
from apps.factory.compile import BuildError
from apps.factory.models import Deliverable
from apps.factory.tasks import purge_old_previews as purge_task
from core.contracts.fakes import FakeLLMClient
from core.contracts.types import ServiceKind

# Fixtures y helpers compartidos con test_builder (pytest las resuelve por nombre).
from apps.factory.tests.test_builder import _settings, cf, example, lead_id, make_builder, repo  # noqa: F401


pytestmark = pytest.mark.django_db


def landing_builder(repo, compile_fn):
    llm = FakeLLMClient(contents={ServiceKind.LANDING: example("landing")})
    return TemplateServiceBuilder(repo=repo, llm=llm, compile_fn=compile_fn)


def compile_ok(kind, build_dir):
    (build_dir / "node_modules" / "pkg").mkdir(parents=True)
    (build_dir / "node_modules" / "pkg" / "i.js").write_text("x")
    out = build_dir / "out"
    out.mkdir()
    (out / "index.html").write_text("<html><head></head><body>hola</body></html>")
    return out


# --- node_modules ---------------------------------------------------------------------


def test_build_ok_borra_node_modules_y_conserva_la_salida(repo, lead_id, cf):
    d = landing_builder(repo, compile_ok).build(ServiceKind.LANDING, lead_id)
    build_dir = Path(Deliverable.objects.get(pk=d.id).build_path).parent
    assert d.preview_url
    assert (build_dir / "out" / "index.html").exists()
    assert not (build_dir / "node_modules").exists()


def test_build_fallido_borra_node_modules(repo, lead_id, cf):
    def broken(kind, build_dir):
        (build_dir / "node_modules").mkdir()
        raise BuildError("boom")

    d = landing_builder(repo, broken).build(ServiceKind.LANDING, lead_id)
    build_dir = Path(Deliverable.objects.get(pk=d.id).build_path)
    assert build_dir.exists() and not (build_dir / "node_modules").exists()


def test_excepcion_inesperada_borra_node_modules(repo, lead_id):
    seen = {}

    def boom(kind, build_dir):
        (build_dir / "node_modules").mkdir()
        seen["dir"] = build_dir
        raise RuntimeError("inesperado")

    with pytest.raises(RuntimeError):
        landing_builder(repo, boom).build(ServiceKind.LANDING, lead_id)
    assert not (seen["dir"] / "node_modules").exists()


def test_sin_node_modules_no_falla(repo, lead_id):
    builder, _ = make_builder(repo)
    assert builder.build(ServiceKind.BOT_WHATSAPP, lead_id).id


# --- purge de builds viejos -----------------------------------------------------------


def aged(path: Path, days: int, follow: bool = True) -> None:
    ts = (timezone.now() - timedelta(days=days)).timestamp()
    os.utime(path, (ts, ts), follow_symlinks=follow)


def make_build(root: Path, name: str, days: int) -> Path:
    p = root / name
    p.mkdir(parents=True)
    (p / "f.txt").write_text("x")
    aged(p, days)
    return p


@pytest.fixture
def root(settings):
    r = Path(settings.BUILDS_DIR)
    r.mkdir(parents=True, exist_ok=True)
    return r


def test_purge_borra_viejos_y_deja_recientes(root):
    old = make_build(root, "1-20200101-000000", 61)
    new = make_build(root, "2-20260101-000000", 5)
    assert builder_mod.purge_old_builds() == 1
    assert not old.exists() and new.exists()
    assert builder_mod.purge_old_builds() == 0


def test_purge_respeta_el_setting(settings, root):
    settings.BUILDS_RETENTION_DAYS = 3
    old = make_build(root, "1-x", 4)
    assert builder_mod.purge_old_builds() == 1 and not old.exists()


def test_purge_sin_directorio_no_falla(settings):
    assert not Path(settings.BUILDS_DIR).exists()
    assert builder_mod.purge_old_builds() == 0


def test_purge_no_sigue_symlinks(root, tmp_path):
    outside = make_build(tmp_path / "afuera", "datos", 400)
    link = root / "9-link"
    link.symlink_to(outside, target_is_directory=True)
    aged(link, 400, follow=False)
    builder_mod.purge_old_builds()
    assert (outside / "f.txt").exists()


def test_purge_ignora_archivos_sueltos(root):
    f = root / "nota.txt"
    f.write_text("x")
    aged(f, 400)
    assert builder_mod.purge_old_builds() == 0 and f.exists()


def test_tarea_purge_tambien_limpia_builds(root, cf):
    old = make_build(root, "1-viejo", 90)
    purge_task.delay().get()
    assert not old.exists()
