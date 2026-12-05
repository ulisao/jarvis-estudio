"""S2: vistas del panel para adjuntos (staff, galería, descarga, ZIP, caption)."""

import io
import zipfile

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.archivos import servicios
from apps.archivos.models import Adjunto

pytestmark = pytest.mark.django_db
HX = {"HTTP_HX_REQUEST": "true"}


def subir(objeto, nombre="foto.png", datos=b"x" * 10):
    return servicios.crear_adjunto(objeto, SimpleUploadedFile(nombre, datos))


def url_subir(modelo, pk):
    return reverse("panel:archivos_subir", args=[modelo, pk])


def test_subir_varios(staff_client, media, pieza):
    r = staff_client.post(url_subir("pieza", pieza.pk), {"archivos": [
        SimpleUploadedFile("01.png", b"a"), SimpleUploadedFile("02.mp4", b"bb")]})
    assert r.status_code == 302 and r["Location"] == reverse("panel:pieza_detalle", args=[pieza.pk])
    assert list(Adjunto.objects.values_list("nombre", "orden")) == [("01.png", 1), ("02.mp4", 2)]


def test_subir_htmx_devuelve_bloque(staff_client, media, proyecto):
    r = staff_client.post(url_subir("proyecto", proyecto.pk), {"archivos": SimpleUploadedFile("a.pdf", b"%PDF")}, **HX)
    assert r.status_code == 200 and 'id="archivos"' in r.content.decode() and "a.pdf" in r.content.decode()


def test_subir_extension_invalida_informa_y_no_guarda(staff_client, media, consulta):
    r = staff_client.post(url_subir("consulta", consulta.pk), {"archivos": [
        SimpleUploadedFile("ok.png", b"a"), SimpleUploadedFile("mal.exe", b"b")]}, **HX)
    html = r.content.decode()
    assert "mal.exe" in html and "extensión no permitida" in html
    assert list(Adjunto.objects.values_list("nombre", flat=True)) == ["ok.png"]


def test_subir_demasiado_grande(staff_client, media, pieza):
    r = staff_client.post(url_subir("pieza", pieza.pk), {"archivos": SimpleUploadedFile("g.png", b"0" * (1024 * 1024 + 1))}, **HX)
    assert "pesa más de 1 MB" in r.content.decode() and Adjunto.objects.count() == 0


def test_subir_modelo_desconocido_404(staff_client, media):
    assert staff_client.post(url_subir("lead", 1), {}).status_code == 404


def test_galeria_por_tipo(staff_client, media, pieza):
    img = subir(pieza, "foto.png")
    vid = subir(pieza, "clip.mp4")
    pdf = subir(pieza, "doc.pdf", b"%PDF")
    txt = subir(pieza, "nota.txt", "hola ñandú".encode())
    zp = subir(pieza, "todo.zip", b"PK")
    html = staff_client.get(reverse("panel:pieza_detalle", args=[pieza.pk])).content.decode()
    ver = lambda a: reverse("panel:archivo_ver", args=[a.pk])
    assert f'<img src="{ver(img)}"' in html
    assert f'<video controls' in html and ver(vid) in html
    assert f'href="{ver(pdf)}"' in html
    assert "hola ñandú" in html
    assert reverse("panel:archivo_descargar", args=[zp.pk]) in html
    assert reverse("panel:archivos_zip", args=["pieza", pieza.pk]) in html
    assert "multiple" in html and "hx-confirm" in html


def test_bloque_en_proyecto_y_consulta(staff_client, media, proyecto, consulta):
    for nombre, obj in (("proyecto", proyecto), ("consulta", consulta)):
        a = subir(obj, f"{nombre}.png")
        html = staff_client.get(reverse(f"panel:{nombre}_detalle", args=[obj.pk])).content.decode()
        assert reverse("panel:archivo_ver", args=[a.pk]) in html


def test_ver_y_descargar(staff_client, media, pieza):
    a = subir(pieza, "foto.png", b"PNGDATA")
    r = staff_client.get(reverse("panel:archivo_ver", args=[a.pk]))
    assert r.status_code == 200 and b"".join(r.streaming_content) == b"PNGDATA"
    assert r["X-Content-Type-Options"] == "nosniff" and r["Content-Type"] == "image/png"
    d = staff_client.get(reverse("panel:archivo_descargar", args=[a.pk]))
    assert "attachment" in d["Content-Disposition"] and "foto.png" in d["Content-Disposition"]
    assert b"".join(d.streaming_content) == b"PNGDATA"


def test_zip_todo(staff_client, media, pieza):
    subir(pieza, "a.png", b"A")
    subir(pieza, "b.txt", b"B")
    r = staff_client.get(reverse("panel:archivos_zip", args=["pieza", pieza.pk]))
    assert r["Content-Type"] == "application/zip" and r.streaming
    assert f'filename="pieza-{pieza.pk}.zip"' in r["Content-Disposition"] and "attachment" in r["Content-Disposition"]
    z = zipfile.ZipFile(io.BytesIO(b"".join(r.streaming_content)))
    assert z.namelist() == ["01_a.png", "02_b.txt"] and z.read("02_b.txt") == b"B"


def test_zip_vacio_404(staff_client, media, pieza):
    assert staff_client.get(reverse("panel:archivos_zip", args=["pieza", pieza.pk])).status_code == 404


def test_borrar(staff_client, media, pieza, django_capture_on_commit_callbacks):
    a = subir(pieza)
    ruta = media / a.archivo.name
    assert staff_client.get(reverse("panel:archivo_borrar", args=[a.pk])).status_code == 405
    with django_capture_on_commit_callbacks(execute=True):
        r = staff_client.post(reverse("panel:archivo_borrar", args=[a.pk]), **HX)
    assert r.status_code == 200 and Adjunto.objects.count() == 0 and not ruta.exists()


def test_solo_staff(user_client, client, media, pieza):
    a = subir(pieza)
    urls = [reverse("panel:archivo_ver", args=[a.pk]), reverse("panel:archivo_descargar", args=[a.pk]),
            reverse("panel:archivos_zip", args=["pieza", pieza.pk])]
    for u in urls:
        assert user_client.get(u).status_code == 302
    assert user_client.post(url_subir("pieza", pieza.pk), {}).status_code == 302
    assert user_client.post(reverse("panel:archivo_borrar", args=[a.pk])).status_code == 302
    assert Adjunto.objects.count() == 1


def test_anonimo_redirige(client, media, pieza):
    a = subir(pieza)
    assert client.get(reverse("panel:archivo_ver", args=[a.pk])).status_code == 302


def test_traversal_404(staff_client, media, pieza, tmp_path):
    (tmp_path / "secreto.txt").write_text("s")
    a = subir(pieza)
    Adjunto.objects.filter(pk=a.pk).update(archivo="../../secreto.txt")
    assert staff_client.get(reverse("panel:archivo_ver", args=[a.pk])).status_code == 404
    assert staff_client.get(reverse("panel:archivo_descargar", args=[a.pk])).status_code == 404


def test_archivo_faltante_404(staff_client, media, pieza):
    a = subir(pieza)
    (media / a.archivo.name).unlink()
    assert staff_client.get(reverse("panel:archivo_ver", args=[a.pk])).status_code == 404


def test_tunel_404(staff_client, media, pieza):
    a = subir(pieza)
    r = staff_client.get(reverse("panel:archivo_ver", args=[a.pk]), HTTP_CF_RAY="x", HTTP_CF_CONNECTING_IP="1.1.1.1")
    assert r.status_code == 404


def test_caption_se_guarda_y_se_muestra(staff_client, media, pieza):
    r = staff_client.post(reverse("panel:pieza_caption", args=[pieza.pk]), {"caption": "Hola mundo\n#tag"})
    assert r.status_code == 302 and r["Location"] == reverse("panel:pieza_detalle", args=[pieza.pk])
    pieza.refresh_from_db()
    assert pieza.caption == "Hola mundo\n#tag"
    html = staff_client.get(reverse("panel:pieza_detalle", args=[pieza.pk])).content.decode()
    assert "Hola mundo" in html and "Copiar" in html
    assert html.index("Hola mundo") < html.index('id="archivos"')


def test_pieza_detalle_sigue_guardando_ficha(staff_client, media, pieza):
    pieza.caption = "c"
    pieza.save()
    r = staff_client.post(reverse("panel:pieza_detalle", args=[pieza.pk]), {"idea": "Nueva", "estado": "idea"})
    assert r.status_code == 302
    pieza.refresh_from_db()
    assert (pieza.idea, pieza.caption) == ("Nueva", "c")


def test_subir_archivo_enorme_413_y_no_aterriza(staff_client, media, pieza):
    """Un archivo sobre el tope se descarta al vuelo: 413, mensaje en el parcial, nada en disco."""
    grande = SimpleUploadedFile("g.png", b"0" * (1024 * 1024 + 1))
    chico = SimpleUploadedFile("ok.png", b"a")
    r = staff_client.post(url_subir("pieza", pieza.pk), {"archivos": [grande, chico]}, **HX)
    html = r.content.decode()
    assert r.status_code == 413 and "g.png" in html and "pesa más de 1 MB" in html
    assert list(Adjunto.objects.values_list("nombre", flat=True)) == ["ok.png"]
    assert not any(p.name.startswith("g") for p in (media / "adjuntos").rglob("*"))


def test_subir_normal_sigue_andando_con_csrf_activo(media, pieza, django_user_model):
    from django.test import Client
    user = django_user_model.objects.create_user("u2", password="x", is_staff=True)
    c = Client(enforce_csrf_checks=True)
    c.force_login(user)
    r = c.post(url_subir("pieza", pieza.pk), {"archivos": SimpleUploadedFile("a.png", b"a")})
    assert r.status_code == 403 and Adjunto.objects.count() == 0  # sigue exigiendo CSRF
    c.cookies["csrftoken"] = "a" * 32
    r = c.post(url_subir("pieza", pieza.pk), {"archivos": SimpleUploadedFile("a.png", b"a"),
                                             "csrfmiddlewaretoken": "a" * 32})
    assert r.status_code == 302 and Adjunto.objects.count() == 1


def test_handler_corta_al_pasar_el_tope(settings):
    from django.core.files.uploadhandler import SkipFile

    from apps.archivos.upload import TopeArchivoHandler
    settings.ADJUNTOS_MAX_MB = 1
    h = TopeArchivoHandler()
    h.new_file("archivos", "g.png", "image/png", None)
    assert h.receive_data_chunk(b"0" * 1024 * 1024, 0) == b"0" * 1024 * 1024
    with pytest.raises(SkipFile):
        h.receive_data_chunk(b"0", 1024 * 1024)
    assert h.excedidos == ["g.png"]
    h.new_file("archivos", "ok.png", "image/png", None)  # el contador se reinicia por archivo
    assert h.receive_data_chunk(b"a", 0) == b"a"
