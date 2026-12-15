"""Control de calidad del render: tamaño, fps, duración y audio antes de `listo`."""

import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from apps.marketing import calidad

REEL = {"formato": "reel", "escenas": [{"duracion_s": 2}, {"duracion_s": 1}]}


def _png(ruta: Path, tam):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", tam).save(ruta)


def test_placas_con_el_tamano_correcto(tmp_path):
    _png(tmp_path / "a/01.png", (1080, 1350))
    assert calidad.revisar({"formato": "carrusel"}, ["a/01.png"], tmp_path) == []


def test_placa_con_otro_tamano_o_rota(tmp_path):
    _png(tmp_path / "a/01.png", (1080, 1080))
    (tmp_path / "a/02.png").write_bytes(b"no es png")
    problemas = calidad.revisar({"formato": "carrusel"}, ["a/01.png", "a/02.png"], tmp_path)
    assert any("1080×1080" in p for p in problemas)
    assert any("no se puede abrir" in p for p in problemas)


def test_archivo_faltante_vacio_o_sin_archivos(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a/01.png").write_bytes(b"")
    problemas = calidad.revisar({"formato": "historia"}, ["a/01.png", "a/02.png"], tmp_path)
    assert any("vacío" in p for p in problemas) and any("no existe" in p for p in problemas)
    assert calidad.revisar({"formato": "historia"}, [], tmp_path) == ["el render no devolvió archivos"]


def test_reel_cortado_pesa_poco(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a/reel.mp4").write_bytes(b"x" * 100)
    assert any("incompleto" in p for p in calidad.revisar(REEL, ["a/reel.mp4"], tmp_path))


def test_reel_sin_video(tmp_path):
    _png(tmp_path / "a/01.png", (1080, 1920))
    assert "el reel no tiene video" in calidad.revisar(REEL, ["a/01.png"], tmp_path)


def _video(ruta: Path, ancho: int, alto: int, segundos: float, audio: bool = False):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size={ancho}x{alto}:rate=30:duration={segundos}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=duration={segundos}", "-shortest"]
    cmd += ["-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast", str(ruta)]
    subprocess.run(cmd, check=True)


@pytest.mark.skipif(not shutil.which("ffprobe") or not shutil.which("ffmpeg"), reason="sin ffmpeg")
def test_reel_real_bien_y_mal(tmp_path, monkeypatch):
    monkeypatch.setattr(calidad, "MP4_MIN_BYTES", 0)
    _video(tmp_path / "ok/reel.mp4", 1080, 1920, 3)
    assert calidad.revisar(REEL, ["ok/reel.mp4"], tmp_path) == []
    _video(tmp_path / "mal/reel.mp4", 720, 1280, 6)
    problemas = calidad.revisar({**REEL, "audio": {"archivo": "voz.mp3", "palabras": []}}, ["mal/reel.mp4"], tmp_path)
    assert any("720×1280" in p for p in problemas)
    assert any("dura 6.0 s" in p for p in problemas)
    assert any("sin audio" in p for p in problemas)


@pytest.mark.django_db
def test_el_pipeline_no_deja_listo_un_render_roto(activo, llm, renderer, notifier):
    """Con el control prendido, los archivos vacíos del render falso dejan el render `fallido`."""
    from apps.marketing.models import RenderPieza
    from apps.marketing.tests.conftest import crear_pieza
    from apps.marketing.tests.test_pipeline import correr

    activo.MARKETING_CONTROL_CALIDAD = True
    r = correr(crear_pieza().id)
    assert r.estado == RenderPieza.Estado.FALLIDO
    assert r.error.startswith("Control de calidad:") and "vacío" in r.error
