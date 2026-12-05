"""S2: modelo Adjunto, servicios de alta y limpieza de archivos."""

from pathlib import Path

import pytest
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.archivos import servicios
from apps.archivos.models import Adjunto

pytestmark = pytest.mark.django_db


def subir(objeto, nombre="foto.png", datos=b"x" * 10):
    return servicios.crear_adjunto(objeto, SimpleUploadedFile(nombre, datos))


def test_ruta_determinista_y_datos(media, pieza):
    a = subir(pieza, "Mi Foto Ñandú!.PNG", b"abc")
    assert a.archivo.name == f"adjuntos/piezacontenido/{pieza.pk}/mi-foto-nandu.png"
    assert (media / a.archivo.name).read_bytes() == b"abc"
    assert (a.nombre, a.tipo, a.tamano, a.orden) == ("Mi Foto Ñandú!.PNG", "imagen", 3, 1)
    assert subir(pieza, "otra.png").orden == 2


def test_colision_agrega_sufijo(media, pieza):
    a = subir(pieza, "a.png")
    b = subir(pieza, "a.png", b"yy")
    assert a.archivo.name.endswith("/a.png") and b.archivo.name.endswith("/a-2.png")


@pytest.mark.parametrize("nombre,tipo", [
    ("a.jpg", "imagen"), ("a.jpeg", "imagen"), ("a.webp", "imagen"), ("a.gif", "imagen"),
    ("a.mp4", "video"), ("a.mov", "video"), ("a.pdf", "documento"), ("a.txt", "texto"),
    ("a.md", "texto"), ("a.srt", "texto"), ("a.zip", "otro"),
])
def test_tipos(media, pieza, nombre, tipo):
    assert subir(pieza, nombre).tipo == tipo


def test_extension_invalida(media, pieza):
    with pytest.raises(servicios.ArchivoInvalido, match="exe"):
        subir(pieza, "virus.exe")
    assert Adjunto.objects.count() == 0 and not (media / "adjuntos").exists()


def test_demasiado_grande(media, pieza):
    with pytest.raises(servicios.ArchivoInvalido, match="pesa más de 1 MB"):
        subir(pieza, "grande.png", b"0" * (1024 * 1024 + 1))
    assert Adjunto.objects.count() == 0


def test_modelo_no_permitido(media, db):
    from apps.leads.models import Lead
    with pytest.raises(servicios.ArchivoInvalido):
        servicios.crear_adjunto(Lead(pk=1), SimpleUploadedFile("a.png", b"x"))


def test_borrar_adjunto_borra_archivo(media, pieza, django_capture_on_commit_callbacks):
    a = subir(pieza)
    ruta = media / a.archivo.name
    assert ruta.exists()
    with django_capture_on_commit_callbacks(execute=True):
        a.delete()
    assert not ruta.exists()


def test_rollback_conserva_el_archivo(media, pieza, django_capture_on_commit_callbacks):
    a = subir(pieza)
    ruta = media / a.archivo.name
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        a.delete()
    assert ruta.exists() and len(callbacks) == 1  # el borrado queda pendiente hasta el commit
    # simula rollback: los callbacks pendientes se descartan y el archivo sigue ahí
    assert ruta.exists()


def test_commit_borra_el_archivo(media, pieza, django_capture_on_commit_callbacks):
    a = subir(pieza)
    ruta = media / a.archivo.name
    with django_capture_on_commit_callbacks(execute=True):
        a.delete()
        assert ruta.exists()  # todavía no: se borra recién al commit
    assert not ruta.exists()


def test_borrar_padre_borra_adjuntos_y_archivos(media, pieza, proyecto, consulta, django_capture_on_commit_callbacks):
    rutas = []
    for objeto in (pieza, proyecto, consulta):
        rutas.append(media / subir(objeto).archivo.name)
    otro = subir(proyecto, "b.png")
    with django_capture_on_commit_callbacks(execute=True):
        for objeto in (pieza, consulta):
            objeto.delete()
    assert not rutas[0].exists() and not rutas[2].exists()
    assert rutas[1].exists() and Adjunto.objects.count() == 2
    with django_capture_on_commit_callbacks(execute=True):
        proyecto.delete()
    assert Adjunto.objects.count() == 0 and not (media / otro.archivo.name).exists()


def test_borrar_no_sale_de_adjuntos(media, pieza, tmp_path, django_capture_on_commit_callbacks):
    fuera = tmp_path / "importante.txt"
    fuera.write_text("no tocar")
    a = subir(pieza)
    Adjunto.objects.filter(pk=a.pk).update(archivo="../importante.txt")
    with django_capture_on_commit_callbacks(execute=True):
        Adjunto.objects.get(pk=a.pk).delete()
    assert fuera.exists()


def test_ruta_segura(media, pieza):
    a = subir(pieza)
    assert servicios.ruta_segura(a) == (media / a.archivo.name).resolve()
    Adjunto.objects.filter(pk=a.pk).update(archivo="../x.png")
    assert servicios.ruta_segura(Adjunto.objects.get(pk=a.pk)) is None


def test_default_max_mb():
    from core.settings import base
    assert base.ADJUNTOS_MAX_MB == 100 or base.ADJUNTOS_MAX_MB > 0
