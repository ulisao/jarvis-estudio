"""S2: regresiones de seguridad de los adjuntos (tipos activos, whitelist, traversal, headers, ZIP)."""

import io
import zipfile

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.archivos import servicios
from apps.archivos.models import Adjunto

pytestmark = pytest.mark.django_db


def subir(objeto, nombre="foto.png", datos=b"x"):
    return servicios.crear_adjunto(objeto, SimpleUploadedFile(nombre, datos))


@pytest.mark.parametrize("nombre", ["x.svg", "x.html", "x.htm", "x.js", "x.exe", "x.php", "x.svg.png.html"])
def test_tipos_activos_rechazados_por_servicio(media, pieza, nombre):
    with pytest.raises(servicios.ArchivoInvalido):
        subir(pieza, nombre)
    assert Adjunto.objects.count() == 0 and not (media / "adjuntos").exists()


@pytest.mark.parametrize("nombre", ["x.svg", "x.html", "x.js"])
def test_tipos_activos_rechazados_por_la_vista(staff_client, media, pieza, nombre):
    r = staff_client.post(reverse("panel:archivos_subir", args=["pieza", pieza.pk]),
                          {"archivos": SimpleUploadedFile(nombre, b"<script>alert(1)</script>")},
                          HTTP_HX_REQUEST="true")
    assert "extensión no permitida" in r.content.decode() and Adjunto.objects.count() == 0


def test_modelo_fuera_de_la_whitelist_404(staff_client, media):
    for modelo in ("lead", "user", "x"):
        assert staff_client.post(reverse("panel:archivos_subir", args=[modelo, 1]), {}).status_code == 404
        assert staff_client.get(reverse("panel:archivos_zip", args=[modelo, 1])).status_code == 404


@pytest.mark.parametrize("nombre", ["", "../../etc/passwd", "adjuntos/../../x", "adjuntos", "a\x00b", "/etc/passwd"])
def test_resolver_no_sale_de_adjuntos(media, nombre):
    assert servicios._resolver(nombre) is None


def test_md_se_sirve_como_text_plain_con_nosniff(staff_client, media, pieza):
    a = subir(pieza, "nota.md", b"<script>alert(1)</script>")
    for nombre in ("archivo_ver", "archivo_descargar"):
        r = staff_client.get(reverse(f"panel:{nombre}", args=[a.pk]))
        assert r["Content-Type"].startswith("text/plain") and r["X-Content-Type-Options"] == "nosniff"


def test_zip_con_nombres_repetidos_no_pisa_entradas(staff_client, media, pieza):
    subir(pieza, "a.png", b"1")
    subir(pieza, "a.png", b"2")
    r = staff_client.get(reverse("panel:archivos_zip", args=["pieza", pieza.pk]))
    z = zipfile.ZipFile(io.BytesIO(b"".join(r.streaming_content)))
    assert z.namelist() == ["01_a.png", "02_a.png"] and [z.read(n) for n in z.namelist()] == [b"1", b"2"]


def test_no_staff_redirige_en_todas_las_vistas(user_client, media, pieza):
    a = subir(pieza)
    for u in (reverse("panel:archivo_ver", args=[a.pk]), reverse("panel:archivo_descargar", args=[a.pk]),
              reverse("panel:archivos_zip", args=["pieza", pieza.pk])):
        r = user_client.get(u)
        assert r.status_code == 302 and "login" in r["Location"]
    r = user_client.post(reverse("panel:archivos_subir", args=["pieza", pieza.pk]),
                         {"archivos": SimpleUploadedFile("b.png", b"b")})
    assert r.status_code == 302 and Adjunto.objects.count() == 1
