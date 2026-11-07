"""12.M3: grabación de pantalla subida a una pieza (validación, guardado, contexto, pipeline)."""

import shutil
import subprocess
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.marketing import contexto
from apps.marketing.models import RenderPieza

from .conftest import crear_pieza, ejemplo

pytestmark = pytest.mark.django_db


def subida(nombre="demo.mp4", datos=b"0" * 2048):
    return SimpleUploadedFile(nombre, datos, content_type="video/mp4")


def test_sin_grabacion_no_hay_asset_ni_ruta(activo):
    p = crear_pieza(formato="reel")
    assert contexto.grabacion(p) is None
    assert not any(a.startswith("grabacion") for a in contexto.contexto_guion(p)["assets"])


@pytest.mark.parametrize("ext", ["mp4", "mov"])
def test_guardar_grabacion_en_la_carpeta_de_la_pieza(activo, ext):
    p = crear_pieza(formato="reel")
    ruta = contexto.guardar_grabacion(p, subida(f"Mi Demo.{ext.upper()}"))
    assert ruta == Path(activo.MEDIA_ROOT) / "marketing" / str(p.pk) / f"grabacion.{ext}"
    assert ruta.read_bytes() == b"0" * 2048
    assert contexto.grabacion(p) == ruta
    assert f"grabacion.{ext}" in contexto.contexto_guion(p)["assets"]


def test_la_grabacion_no_se_cuela_en_otra_pieza(activo):
    p, otra = crear_pieza(formato="reel"), crear_pieza("Otra", formato="reel")
    contexto.guardar_grabacion(p, subida())
    assert contexto.grabacion(otra) is None
    assert "grabacion.mp4" not in contexto.contexto_guion(otra)["assets"]


def test_reemplazar_con_otra_extension_deja_una_sola(activo):
    p = crear_pieza(formato="reel")
    contexto.guardar_grabacion(p, subida("a.mp4"))
    contexto.guardar_grabacion(p, subida("b.mov", b"1" * 100))
    carpeta = Path(activo.MEDIA_ROOT) / "marketing" / str(p.pk)
    assert sorted(f.name for f in carpeta.iterdir()) == ["grabacion.mov"]


@pytest.mark.parametrize("nombre", ["demo.avi", "demo.exe", "demo", "demo.mp4.txt", "../../x.py"])
def test_extension_invalida(activo, nombre):
    p = crear_pieza(formato="reel")
    with pytest.raises(ValueError, match="mp4 o mov"):
        contexto.guardar_grabacion(p, subida(nombre))
    assert contexto.grabacion(p) is None


def test_tamano_maximo_60_mb(activo):
    p = crear_pieza(formato="reel")
    grande = subida()
    grande.size = 60 * 1024 * 1024 + 1
    with pytest.raises(ValueError, match="60 MB"):
        contexto.guardar_grabacion(p, grande)
    assert contexto.grabacion(p) is None


def test_tamano_justo_en_el_limite_se_acepta(activo, monkeypatch):
    p = crear_pieza(formato="reel")
    monkeypatch.setattr(contexto, "GRABACION_MAX_BYTES", 1000)
    contexto.guardar_grabacion(p, subida(datos=b"0" * 1000))
    assert contexto.grabacion(p) is not None


def test_limite_documentado_es_60_mb_y_40_s():
    assert contexto.GRABACION_MAX_BYTES == 60 * 1024 * 1024 and contexto.GRABACION_MAX_S == 40


def test_duracion_de_mas_de_40_s_se_rechaza_y_no_deja_archivo(activo, monkeypatch):
    p = crear_pieza(formato="reel")
    monkeypatch.setattr(contexto, "duracion_s", lambda ruta: 41.0)
    with pytest.raises(ValueError, match="40 s"):
        contexto.guardar_grabacion(p, subida())
    assert contexto.grabacion(p) is None
    monkeypatch.setattr(contexto, "duracion_s", lambda ruta: 40.0)
    contexto.guardar_grabacion(p, subida())
    assert contexto.grabacion(p) is not None


def test_rechazo_por_duracion_conserva_la_grabacion_anterior(activo, monkeypatch):
    p = crear_pieza(formato="reel")
    contexto.guardar_grabacion(p, subida("a.mp4", b"vieja"))
    monkeypatch.setattr(contexto, "duracion_s", lambda ruta: 99.0)
    with pytest.raises(ValueError):
        contexto.guardar_grabacion(p, subida("b.mp4", b"nueva"))
    assert contexto.grabacion(p).read_bytes() == b"vieja"


def test_sin_ffprobe_solo_valida_tamano_y_extension(activo, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda nombre: None)
    assert contexto.duracion_s(Path("lo-que-sea.mp4")) is None
    p = crear_pieza(formato="reel")
    contexto.guardar_grabacion(p, subida())  # no es un video real y se acepta
    assert contexto.grabacion(p) is not None


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="sin ffmpeg/ffprobe")
def test_ffprobe_mide_un_video_chico_real(activo, tmp_path):
    video = tmp_path / "v.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=blue:s=64x64:d=2:r=10", "-pix_fmt", "yuv420p", str(video)],
        check=True, capture_output=True,
    )
    assert 1.5 < contexto.duracion_s(video) < 2.5
    p = crear_pieza(formato="reel")
    contexto.guardar_grabacion(p, subida(datos=video.read_bytes()))
    largo = tmp_path / "largo.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=blue:s=64x64:d=45:r=1", "-pix_fmt", "yuv420p", str(largo)],
        check=True, capture_output=True,
    )
    with pytest.raises(ValueError, match="40 s"):
        contexto.guardar_grabacion(p, subida(datos=largo.read_bytes()))


def _guion_reel_con_grabacion(nombre="grabacion.mp4"):
    g = ejemplo("reel-demo-whatsapp")
    g["escenas"][3] = {"componente": "captura", "video": nombre, "texto": "Demo", "duracion_s": 6, "subtitulo": "Demo"}
    return g


def test_guion_que_usa_la_grabacion_sin_haberla_subido_falla(activo, llm, renderer, notifier):
    from apps.marketing import pipeline

    llm.guiones = [_guion_reel_con_grabacion()]
    p = crear_pieza(formato="reel")
    r = pipeline.generar(p.pk)
    assert r.estado == RenderPieza.Estado.FALLIDO and "grabacion.mp4" in r.error
    assert renderer.calls == []


def test_guion_que_usa_la_grabacion_subida_se_renderiza(activo, llm, renderer, notifier):
    from apps.marketing import pipeline

    llm.guiones = [_guion_reel_con_grabacion()]
    p = crear_pieza(formato="reel")
    contexto.guardar_grabacion(p, subida())
    r = pipeline.generar(p.pk)
    assert r.estado == RenderPieza.Estado.LISTO
    assert renderer.calls[0][0]["escenas"][3]["video"] == "grabacion.mp4"


def test_guion_con_extension_que_no_es_la_subida_falla(activo, llm, renderer, notifier):
    from apps.marketing import pipeline

    llm.guiones = [_guion_reel_con_grabacion("grabacion.mov")]
    p = crear_pieza(formato="reel")
    contexto.guardar_grabacion(p, subida("a.mp4"))
    r = pipeline.generar(p.pk)
    assert r.estado == RenderPieza.Estado.FALLIDO and "grabacion.mov" in r.error
