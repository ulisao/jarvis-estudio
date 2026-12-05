"""12.P1 + T6: ficha con render, métricas, estrategia y subida de grabación en el panel."""

import io
import zipfile
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.estudio.models import PiezaContenido
from apps.marketing import contexto, tasks
from apps.marketing.models import RenderPieza
from core import costs

pytestmark = pytest.mark.django_db
HX = {"HTTP_HX_REQUEST": "true"}
R = RenderPieza.Estado


@pytest.fixture
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.MARKETING_ACTIVO = True
    settings.MARKETING_TOPE_MENSUAL_USD = 3
    settings.MARKETING_IDEAS_POR_SEMANA = 5
    return tmp_path / "media"


@pytest.fixture(autouse=True)
def _cache_limpia():
    from django.core.cache import cache
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def nostaff_client(db):
    """Un cliente aparte (no comparte sesión con `staff_client`) con un usuario sin `is_staff`."""
    c = Client()
    c.force_login(get_user_model().objects.create_user("visita", password="x", is_staff=False))
    return c


@pytest.fixture
def encolado(monkeypatch):
    llamadas = []
    monkeypatch.setattr(tasks.generar_pieza, "delay", lambda *a: llamadas.append(("generar", a)))
    monkeypatch.setattr(tasks.proponer_ideas_semanales, "delay", lambda *a: llamadas.append(("ideas", a)))
    return llamadas


def pieza(idea="Reel demo", **kw):
    datos = {"formato": "carrusel", "estado": "borrador", "pilar": "demostracion", "objetivo": "utilidad"}
    datos.update(kw)
    return PiezaContenido.objects.create(idea=idea, **datos)


def render(p, version=1, estado=R.LISTO, archivos=None, media=None, **kw):
    """Crea el RenderPieza y, con `media`, escribe sus archivos en disco."""
    if archivos is None:
        archivos = ["reel.mp4"] if p.formato == "reel" else ["01.png", "02.png"]
    rutas = [f"marketing/{p.pk}/{version}/{a}" for a in archivos]
    if media is not None:
        for r in rutas:
            f = media / r
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b"contenido:" + r.encode())
    return RenderPieza.objects.create(pieza=p, version=version, estado=estado, archivos=rutas, **kw)


def ficha(client, p):
    return client.get(reverse("panel:pieza_detalle", args=[p.pk]))


# --- Generar / Rehacer ----------------------------------------------------------------


@pytest.mark.parametrize("formato", ["carrusel", "historia"])
def test_generar_aparece_por_formato(staff_client, media, formato):
    html = ficha(staff_client, pieza(formato=formato)).content.decode()
    assert 'data-accion="generar"' in html and "Generar" in html and "Rehacer" not in html


def test_sin_formato_soportado_no_hay_generar(staff_client, media):
    assert 'data-accion="generar"' not in ficha(staff_client, pieza(formato="")).content.decode()
    assert 'data-accion="generar"' not in ficha(staff_client, pieza(formato="post")).content.decode()


def test_rehacer_si_ya_hay_render(staff_client, media):
    p = pieza()
    render(p, estado=R.RECHAZADO)
    html = ficha(staff_client, p).content.decode()
    assert 'data-accion="generar"' in html and "Rehacer" in html


def test_marketing_apagado_oculta_generar_y_rehacer(staff_client, media, settings):
    settings.MARKETING_ACTIVO = False
    p = pieza(formato="reel")
    html = ficha(staff_client, p).content.decode()
    assert 'data-accion="generar"' not in html
    render(p, estado=R.LISTO, media=media)
    html = ficha(staff_client, p).content.decode()
    assert 'data-accion="generar"' not in html and "Rehacer" not in html
    assert "<video controls" in html  # el material ya generado se sigue viendo


def test_generar_encola_la_tarea(staff_client, media, encolado):
    p = pieza()
    r = staff_client.post(reverse("panel:pieza_generar", args=[p.pk]))
    assert encolado == [("generar", (p.pk,))]
    assert r.status_code == 302 and r["Location"] == reverse("panel:pieza_detalle", args=[p.pk])


def test_generar_por_htmx_devuelve_el_bloque_con_polling(staff_client, media, encolado):
    p = pieza()
    r = staff_client.post(reverse("panel:pieza_generar", args=[p.pk]), **HX)
    html = r.content.decode()
    assert r.status_code == 200 and encolado == [("generar", (p.pk,))]
    assert 'id="render-pieza"' in html and "Generación en cola" in html and 'hx-trigger="every 3s"' in html


def test_generar_apagado_no_encola(staff_client, media, settings, encolado):
    settings.MARKETING_ACTIVO = False
    p = pieza()
    r = staff_client.post(reverse("panel:pieza_generar", args=[p.pk]))
    assert r.status_code == 403 and encolado == []


def test_generar_formato_no_soportado_no_encola(staff_client, media, encolado):
    p = pieza(formato="")
    assert staff_client.post(reverse("panel:pieza_generar", args=[p.pk])).status_code == 400
    assert encolado == []


def test_generar_no_encola_dos_veces_si_hay_uno_en_curso(staff_client, media, encolado):
    p = pieza()
    render(p, estado=R.RENDERIZANDO, archivos=[])
    r = staff_client.post(reverse("panel:pieza_generar", args=[p.pk]), **HX)
    assert encolado == [] and "en curso" in r.content.decode()


def test_generar_solo_post_y_solo_staff(staff_client, nostaff_client, media, encolado):
    p = pieza()
    assert staff_client.get(reverse("panel:pieza_generar", args=[p.pk])).status_code == 405
    assert nostaff_client.post(reverse("panel:pieza_generar", args=[p.pk])).status_code == 302
    assert encolado == []


# --- estado y polling -----------------------------------------------------------------


@pytest.mark.parametrize("estado", [R.PENDIENTE, R.RENDERIZANDO])
def test_polling_mientras_pendiente_o_renderizando(staff_client, media, estado):
    p = pieza()
    render(p, estado=estado, archivos=[])
    html = ficha(staff_client, p).content.decode()
    assert 'hx-trigger="every 3s"' in html and reverse("panel:pieza_render", args=[p.pk]) in html


@pytest.mark.parametrize("estado", [R.LISTO, R.FALLIDO, R.APROBADO, R.RECHAZADO])
def test_sin_polling_en_estados_finales(staff_client, media, estado):
    p = pieza()
    render(p, estado=estado, media=media, error="boom" if estado == R.FALLIDO else "")
    assert "every 3s" not in ficha(staff_client, p).content.decode()


def test_fallido_muestra_el_error(staff_client, media):
    p = pieza()
    render(p, estado=R.FALLIDO, archivos=[], error="Guion inválido: escena 2 largo")
    assert "Guion inválido: escena 2 largo" in ficha(staff_client, p).content.decode()


def test_bloque_de_estado_por_htmx(staff_client, media):
    p = pieza()
    render(p, estado=R.RENDERIZANDO, archivos=[])
    r = staff_client.get(reverse("panel:pieza_render", args=[p.pk]))
    html = r.content.decode()
    assert r.status_code == 200 and 'id="render-pieza"' in html and "<html" not in html and "Renderizando" in html


def test_sin_render_no_hay_estado(staff_client, media):
    html = ficha(staff_client, pieza()).content.decode()
    assert "Todavía no se generó" in html


# --- previsualización y descarga ------------------------------------------------------


def test_reel_tiene_video_con_controles(staff_client, media):
    p = pieza(formato="reel")
    render(p, media=media)
    html = ficha(staff_client, p).content.decode()
    assert "<video controls" in html
    assert reverse("panel:pieza_archivo", args=[p.pk, 1, "reel.mp4"]) in html


def test_carrusel_tiene_galeria_de_placas(staff_client, media):
    p = pieza(formato="carrusel")
    render(p, media=media, archivos=["01.png", "02.png", "03.png"])
    html = ficha(staff_client, p).content.decode()
    assert "<video" not in html
    for n in ("01.png", "02.png", "03.png"):
        assert f'src="{reverse("panel:pieza_archivo", args=[p.pk, 1, n])}"' in html


def test_historia_muestra_el_sticker_de_cada_placa(staff_client, media):
    p = pieza(formato="historia")
    guion = {"escenas": [{"componente": "portada", "sticker": "Encuesta: ¿lo hacés a mano?"},
                         {"componente": "cierre", "sticker": "Caja de preguntas"}]}
    render(p, media=media, archivos=["01.png", "02.png", "stickers.txt"], guion=guion)
    html = ficha(staff_client, p).content.decode()
    assert "Encuesta: ¿lo hacés a mano?" in html and "Caja de preguntas" in html
    assert html.count('class="placa"') == 2  # stickers.txt no es una placa


def test_historia_sin_sticker_en_el_guion(staff_client, media):
    p = pieza(formato="historia")
    render(p, media=media, archivos=["01.png"], guion={"escenas": [{"componente": "portada"}]})
    assert "sin sticker" in ficha(staff_client, p).content.decode().lower()


def test_la_ficha_muestra_la_ultima_version(staff_client, media):
    p = pieza(formato="carrusel")
    render(p, 1, R.RECHAZADO, media=media, archivos=["01.png"])
    render(p, 2, R.LISTO, media=media, archivos=["01.png", "02.png"])
    html = ficha(staff_client, p).content.decode()
    assert reverse("panel:pieza_archivo", args=[p.pk, 2, "02.png"]) in html
    assert reverse("panel:pieza_archivo", args=[p.pk, 1, "01.png"]) not in html


def test_archivo_se_sirve_a_staff(staff_client, media):
    p = pieza(formato="reel")
    render(p, media=media)
    r = staff_client.get(reverse("panel:pieza_archivo", args=[p.pk, 1, "reel.mp4"]))
    assert r.status_code == 200 and b"".join(r.streaming_content) == f"contenido:marketing/{p.pk}/1/reel.mp4".encode()
    assert r["Content-Type"] == "video/mp4"


def test_archivo_no_staff_o_anonimo_no_accede(client, nostaff_client, media):
    p = pieza()
    render(p, media=media)
    url = reverse("panel:pieza_archivo", args=[p.pk, 1, "reel.mp4"])
    r = nostaff_client.get(url)
    assert r.status_code == 302 and "login" in r["Location"]
    client.logout()
    assert client.get(url).status_code == 302


@pytest.mark.parametrize("nombre", ["..", ".", "..%2F..%2Fsecreto.txt", "%2e%2e/%2e%2e/secreto.txt",
                                    "..%5Csecreto.txt", "inexistente.png"])
def test_archivo_traversal_y_faltantes_dan_404(staff_client, media, nombre):
    p = pieza()
    render(p, media=media)
    (media.parent / "secreto.txt").write_text("no")
    (media / "secreto.txt").write_text("no")
    r = staff_client.get(f"/panel/contenido/{p.pk}/archivo/1/{nombre}")
    assert r.status_code == 404


def test_archivo_de_otra_pieza_o_version_dan_404(staff_client, media):
    p, otra = pieza(), pieza("Otra")
    render(p, media=media)
    assert staff_client.get(reverse("panel:pieza_archivo", args=[otra.pk, 1, "reel.mp4"])).status_code == 404
    assert staff_client.get(reverse("panel:pieza_archivo", args=[p.pk, 2, "reel.mp4"])).status_code == 404


def test_archivo_symlink_que_escapa_da_404(staff_client, media, tmp_path):
    p = pieza()
    render(p, media=media)
    externo = tmp_path / "fuera.txt"
    externo.write_text("secreto")
    enlace = media / "marketing" / str(p.pk) / "1" / "enlace.txt"
    try:
        enlace.symlink_to(externo)
    except (OSError, NotImplementedError):
        pytest.skip("sin symlinks")
    assert staff_client.get(reverse("panel:pieza_archivo", args=[p.pk, 1, "enlace.txt"])).status_code == 404


def test_descargar_reel_es_el_mp4(staff_client, media):
    p = pieza(formato="reel")
    render(p, media=media)
    r = staff_client.get(reverse("panel:pieza_descargar", args=[p.pk, 1]))
    assert r.status_code == 200 and r["Content-Type"] == "video/mp4"
    assert "attachment" in r["Content-Disposition"] and "reel" in r["Content-Disposition"]
    assert b"".join(r.streaming_content) == f"contenido:marketing/{p.pk}/1/reel.mp4".encode()


def test_descargar_carrusel_es_un_zip_de_pngs(staff_client, media):
    p = pieza(formato="carrusel")
    render(p, media=media, archivos=["01.png", "02.png"])
    r = staff_client.get(reverse("panel:pieza_descargar", args=[p.pk, 1]))
    assert r["Content-Type"] == "application/zip" and "attachment" in r["Content-Disposition"]
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert z.namelist() == ["01.png", "02.png"]
    assert z.read("02.png") == f"contenido:marketing/{p.pk}/1/02.png".encode()


def test_descargar_historia_incluye_stickers_txt(staff_client, media):
    p = pieza(formato="historia")
    render(p, media=media, archivos=["01.png", "stickers.txt"])
    z = zipfile.ZipFile(io.BytesIO(staff_client.get(reverse("panel:pieza_descargar", args=[p.pk, 1])).content))
    assert z.namelist() == ["01.png", "stickers.txt"]


def test_descargar_requiere_staff_y_render_con_archivos(staff_client, nostaff_client, media):
    p = pieza()
    render(p, 1, R.FALLIDO, archivos=[])
    assert staff_client.get(reverse("panel:pieza_descargar", args=[p.pk, 1])).status_code == 404
    assert staff_client.get(reverse("panel:pieza_descargar", args=[p.pk, 9])).status_code == 404
    render(p, 2, R.LISTO, media=media)
    assert nostaff_client.get(reverse("panel:pieza_descargar", args=[p.pk, 2])).status_code == 302


def test_descargar_ignora_rutas_fuera_de_la_carpeta_de_la_pieza(staff_client, media):
    p = pieza(formato="carrusel")
    render(p, media=media, archivos=["01.png"])
    (media / "secreto.txt").write_text("no")
    RenderPieza.objects.filter(pieza=p).update(archivos=[f"marketing/{p.pk}/1/01.png", "../../secreto.txt", "secreto.txt"])
    z = zipfile.ZipFile(io.BytesIO(staff_client.get(reverse("panel:pieza_descargar", args=[p.pk, 1])).content))
    assert z.namelist() == ["01.png"]


# --- aprobar / rechazar ---------------------------------------------------------------


def test_botones_aprobar_y_rechazar_segun_estado(staff_client, media):
    p = pieza()
    r = render(p, estado=R.LISTO, media=media)
    html = ficha(staff_client, p).content.decode()
    assert 'data-accion="aprobar"' in html and 'data-accion="rechazar"' in html
    assert reverse("panel:render_aprobar", args=[r.pk]) in html
    r.estado = R.APROBADO
    r.save()
    html = ficha(staff_client, p).content.decode()
    assert 'data-accion="aprobar"' not in html and 'data-accion="rechazar"' in html
    r.estado = R.FALLIDO
    r.save()
    html = ficha(staff_client, p).content.decode()
    assert 'data-accion="aprobar"' not in html and 'data-accion="rechazar"' not in html


def test_aprobar(staff_client, media):
    p = pieza()
    r = render(p, media=media)
    resp = staff_client.post(reverse("panel:render_aprobar", args=[r.pk]))
    r.refresh_from_db()
    assert r.estado == R.APROBADO
    assert resp.status_code == 302 and resp["Location"] == reverse("panel:pieza_detalle", args=[p.pk])


def test_aprobar_por_htmx_devuelve_el_bloque(staff_client, media):
    p = pieza()
    r = render(p, media=media)
    resp = staff_client.post(reverse("panel:render_aprobar", args=[r.pk]), **HX)
    html = resp.content.decode()
    assert resp.status_code == 200 and 'id="render-pieza"' in html and "Aprobado" in html


def test_aprobar_estado_invalido_muestra_el_mensaje(staff_client, media):
    p = pieza()
    r = render(p, estado=R.FALLIDO, archivos=[])
    resp = staff_client.post(reverse("panel:render_aprobar", args=[r.pk]), **HX)
    r.refresh_from_db()
    assert resp.status_code == 200 and r.estado == R.FALLIDO
    assert "solo se aprueba un render listo" in resp.content.decode()
    resp = staff_client.post(reverse("panel:render_aprobar", args=[r.pk]))  # sin HTMX: página completa
    assert resp.status_code == 200 and "solo se aprueba un render listo" in resp.content.decode()


def test_rechazar_con_motivo_vuelve_la_pieza_a_idea(staff_client, media):
    p = pieza(estado="borrador")
    r = render(p, media=media)
    resp = staff_client.post(reverse("panel:render_rechazar", args=[r.pk]), {"motivo": "Muy texto"})
    r.refresh_from_db()
    p.refresh_from_db()
    assert resp.status_code == 302
    assert (r.estado, r.motivo_rechazo, p.estado) == (R.RECHAZADO, "Muy texto", "idea")


def test_rechazar_sin_motivo_muestra_el_error(staff_client, media):
    p = pieza()
    r = render(p, media=media)
    resp = staff_client.post(reverse("panel:render_rechazar", args=[r.pk]), {"motivo": "  "}, **HX)
    r.refresh_from_db()
    assert r.estado == R.LISTO and "necesita un motivo" in resp.content.decode()


def test_rechazar_estado_invalido(staff_client, media):
    p = pieza()
    r = render(p, estado=R.PENDIENTE, archivos=[])
    resp = staff_client.post(reverse("panel:render_rechazar", args=[r.pk]), {"motivo": "x"}, **HX)
    assert "solo se rechaza un render listo o aprobado" in resp.content.decode()


def test_aprobar_rechazar_solo_staff_y_post(staff_client, nostaff_client, media):
    p = pieza()
    r = render(p, media=media)
    assert staff_client.get(reverse("panel:render_aprobar", args=[r.pk])).status_code == 405
    assert nostaff_client.post(reverse("panel:render_aprobar", args=[r.pk])).status_code == 302
    assert nostaff_client.post(reverse("panel:render_rechazar", args=[r.pk]), {"motivo": "x"}).status_code == 302
    r.refresh_from_db()
    assert r.estado == R.LISTO


def test_aprobar_render_inexistente_404(staff_client, media):
    assert staff_client.post(reverse("panel:render_aprobar", args=[999])).status_code == 404


# --- historial y gasto ----------------------------------------------------------------


def test_historial_de_versiones_con_costo(staff_client, media):
    p = pieza()
    render(p, 1, R.RECHAZADO, media=media, usd=Decimal("0.1234"), motivo_rechazo="Muy largo")
    render(p, 2, R.LISTO, media=media, usd=Decimal("0.0500"))
    html = ficha(staff_client, p).content.decode()
    assert "Historial de versiones" in html and "US$ 0.1234" in html and "US$ 0.0500" in html
    assert "Muy largo" in html
    assert html.index(">v2<") < html.index(">v1<")


def test_contenido_muestra_gasto_del_mes_vs_tope(staff_client, media, settings):
    settings.MARKETING_TOPE_MENSUAL_USD = 3
    costs.track("anthropic", "marketing_guion", "0.75")
    r = staff_client.get(reverse("panel:contenido"))
    html = r.content.decode()
    assert "US$ 0.75" in html and "US$ 3.00" in html
    assert r.context["marketing_gasto"]["tope"] == Decimal("3.00")
    assert r.context["marketing_gasto"]["guiones"] == Decimal("0.75")


# --- métricas -------------------------------------------------------------------------


def test_form_de_metricas_guarda_y_sella_la_fecha(staff_client, media):
    p = pieza(estado="publicado")
    url = reverse("panel:pieza_metricas", args=[p.pk])
    r = staff_client.post(url, {"likes": "120", "comentarios": "8", "guardados": "30", "compartidos": "5",
                                "alcance": "1500", "consultas": "2", "tema": "automatizacion"})
    p.refresh_from_db()
    assert r.status_code == 302 and r["Location"] == reverse("panel:pieza_detalle", args=[p.pk])
    assert (p.likes, p.comentarios, p.guardados, p.compartidos, p.alcance, p.consultas, p.tema) == (
        120, 8, 30, 5, 1500, 2, "automatizacion")
    assert p.metricas_actualizadas is not None and abs(timezone.now() - p.metricas_actualizadas) < timedelta(minutes=1)


def test_metricas_vacias_quedan_en_none_y_sin_fecha(staff_client, media):
    p = pieza()
    staff_client.post(reverse("panel:pieza_metricas", args=[p.pk]), {"likes": "", "tema": "solo tema"})
    p.refresh_from_db()
    assert p.likes is None and p.metricas_actualizadas is None and p.tema == "solo tema"


def test_metricas_invalidas_no_guardan_nada(staff_client, media):
    p = pieza(likes=5)
    r = staff_client.post(reverse("panel:pieza_metricas", args=[p.pk]), {"likes": "-3", "comentarios": "abc"})
    p.refresh_from_db()
    assert p.likes == 5 and p.metricas_actualizadas is None
    assert r.status_code == 200 and "Métricas" in r.content.decode()


def test_metricas_solo_staff_y_post(staff_client, nostaff_client, media):
    p = pieza()
    assert nostaff_client.post(reverse("panel:pieza_metricas", args=[p.pk]), {"likes": "1"}).status_code == 302
    p.refresh_from_db()
    assert p.likes is None
    assert staff_client.get(reverse("panel:pieza_metricas", args=[p.pk])).status_code == 405


def test_ficha_muestra_el_puntaje_y_los_valores(staff_client, media):
    p = pieza(likes=10, guardados=2, comentarios=1)  # 10 + 6 + 2 = 18
    html = ficha(staff_client, p).content.decode()
    assert "Puntaje" in html and "18" in html and 'value="10"' in html
    assert "Sin métricas" in ficha(staff_client, pieza("Otra cosa distinta")).content.decode()


def test_ficha_sigue_guardando_los_campos_de_siempre(staff_client, media):
    p = pieza()
    r = staff_client.post(reverse("panel:pieza_detalle", args=[p.pk]), {"idea": "Nueva idea", "estado": "idea"})
    p.refresh_from_db()
    assert r.status_code == 302 and p.idea == "Nueva idea"


def test_aviso_se_parece_a(staff_client, media):
    vieja = pieza("Cómo automatizar tus turnos con WhatsApp", tema="turnos", estado="publicado")
    p = pieza("Cómo automatizar tus turnos con WhatsApp hoy", tema="turnos")
    html = ficha(staff_client, p).content.decode()
    assert "Se parece a:" in html and reverse("panel:pieza_detalle", args=[vieja.pk]) in html
    assert "Cómo automatizar tus turnos con WhatsApp</a>" in html


def test_sin_parecidas_no_hay_aviso(staff_client, media):
    pieza("Reel sobre mantenimiento de sitios web")
    p = pieza("Carrusel de tarifas del bot")
    assert "Se parece a:" not in ficha(staff_client, p).content.decode()


# --- estrategia -----------------------------------------------------------------------


def _medida(idea, pilar, formato, objetivo, fecha, **metricas):
    return PiezaContenido.objects.create(
        idea=idea, estado="publicado", pilar=pilar, formato=formato, objetivo=objetivo, fecha=fecha, tema=idea[:10],
        metricas_actualizadas=timezone.now(), **metricas)


def test_estrategia_sin_datos_suficientes(staff_client, media):
    _medida("Reel unico", "demostracion", "historia", "utilidad", date(2026, 11, 2), likes=10)
    r = staff_client.get(reverse("panel:estrategia"))
    html = r.content.decode()
    assert r.context["datos_suficientes"] is False
    assert "Todavía mezcla balanceada: faltan datos de ~8 semanas" in html
    assert r.context["mix"] == {"explotar": 0, "explorar": 5}


def test_estrategia_con_datos_suficientes_muestra_ranking_y_mix(staff_client, media):
    _medida("Reel uno", "demostracion", "historia", "utilidad", date(2026, 9, 1), likes=100)
    _medida("Reel dos", "demostracion", "historia", "utilidad", date(2026, 9, 8), likes=50)
    _medida("Carrusel tres", "educacion", "carrusel", "confianza", date(2026, 11, 10), likes=10)
    r = staff_client.get(reverse("panel:estrategia"))
    html = r.content.decode()
    assert r.context["datos_suficientes"] is True
    assert "Todavía mezcla balanceada" not in html
    rk = {d["clave"]: d["filas"] for d in r.context["ranking"]}
    assert rk["pilar"][0]["valor"] == "demostracion"
    assert rk["pilar"][0]["promedio"] == 75.0 and rk["pilar"][0]["cantidad"] == 2
    assert r.context["mix"] == {"explotar": 3, "explorar": 2}
    assert "75.0" in html and "Explotar" in html and "Explorar" in html


def test_estrategia_muestra_temas_recientes(staff_client, media):
    PiezaContenido.objects.create(idea="a", fecha=date(2026, 11, 2), tema="turnos")
    PiezaContenido.objects.create(idea="b", fecha=date(2026, 11, 9), tema="pagos")
    r = staff_client.get(reverse("panel:estrategia"))
    assert r.context["temas_recientes"] == ["pagos", "turnos"]
    assert "pagos" in r.content.decode()


def test_estrategia_conserva_las_secciones_de_siempre(staff_client, media):
    html = staff_client.get(reverse("panel:estrategia")).content.decode()
    assert "La base" in html and "Para empezar" in html


def test_boton_proponer_ideas_solo_si_esta_activo(staff_client, media, settings):
    assert 'data-accion="proponer-ideas"' in staff_client.get(reverse("panel:estrategia")).content.decode()
    settings.MARKETING_ACTIVO = False
    assert 'data-accion="proponer-ideas"' not in staff_client.get(reverse("panel:estrategia")).content.decode()
    assert staff_client.post(reverse("panel:estrategia_ideas")).status_code == 403


def test_proponer_ideas_encola_la_tarea(staff_client, media, encolado):
    r = staff_client.post(reverse("panel:estrategia_ideas"))
    assert encolado == [("ideas", ())]
    assert r.status_code == 302 and r["Location"].startswith(reverse("panel:estrategia"))


def test_proponer_ideas_solo_staff_y_post(staff_client, nostaff_client, media, encolado):
    assert nostaff_client.post(reverse("panel:estrategia_ideas")).status_code == 302
    assert staff_client.get(reverse("panel:estrategia_ideas")).status_code == 405
    assert encolado == []


def test_banco_muestra_el_por_que_de_las_ideas_del_agente(staff_client, media):
    PiezaContenido.objects.create(idea="Idea del agente", estado="idea", semana="banco", pilar="educacion",
                                  texto="Por qué: responde la duda más frecuente de los comercios")
    PiezaContenido.objects.create(idea="Idea manual", estado="idea", semana="banco", pilar="educacion", texto="otra nota")
    html = staff_client.get(reverse("panel:contenido"), {"vista": "banco"}).content.decode()
    assert "Por qué: responde la duda más frecuente de los comercios" in html
    assert "otra nota" not in html


# --- grabación ------------------------------------------------------------------------


def subida(nombre="demo.mp4", datos=b"0" * 2048):
    return SimpleUploadedFile(nombre, datos, content_type="video/mp4")


def test_subir_grabacion(staff_client, media):
    p = pieza()
    r = staff_client.post(reverse("panel:pieza_grabacion", args=[p.pk]), {"archivo": subida()})
    assert r.status_code == 302 and r["Location"] == reverse("panel:pieza_detalle", args=[p.pk])
    assert (media / "marketing" / str(p.pk) / "grabacion.mp4").read_bytes() == b"0" * 2048
    html = ficha(staff_client, p).content.decode()
    assert "grabacion.mp4" in html and "Grabación de pantalla" in html


def test_subir_grabacion_extension_invalida(staff_client, media):
    p = pieza()
    r = staff_client.post(reverse("panel:pieza_grabacion", args=[p.pk]), {"archivo": subida("demo.avi")})
    assert r.status_code == 200 and "mp4 o mov" in r.content.decode()
    assert contexto.grabacion(p) is None


def test_subir_grabacion_demasiado_grande(staff_client, media, monkeypatch):
    p = pieza()
    monkeypatch.setattr(contexto, "GRABACION_MAX_BYTES", 100)
    r = staff_client.post(reverse("panel:pieza_grabacion", args=[p.pk]), {"archivo": subida()})
    assert r.status_code == 200 and "pesa demasiado" in r.content.decode()
    assert contexto.grabacion(p) is None


def test_subir_grabacion_demasiado_larga(staff_client, media, monkeypatch):
    p = pieza()
    monkeypatch.setattr(contexto, "duracion_s", lambda ruta: 75.0)
    r = staff_client.post(reverse("panel:pieza_grabacion", args=[p.pk]), {"archivo": subida()})
    assert "40 s" in r.content.decode() and contexto.grabacion(p) is None


def test_subir_sin_archivo(staff_client, media):
    p = pieza()
    r = staff_client.post(reverse("panel:pieza_grabacion", args=[p.pk]), {})
    assert r.status_code == 200 and contexto.grabacion(p) is None


def test_subir_grabacion_solo_staff(nostaff_client, media):
    p = pieza()
    r = nostaff_client.post(reverse("panel:pieza_grabacion", args=[p.pk]), {"archivo": subida()})
    assert r.status_code == 302 and contexto.grabacion(p) is None


def test_la_grabacion_entra_en_el_contexto_de_la_pieza(staff_client, media):
    p = pieza()
    staff_client.post(reverse("panel:pieza_grabacion", args=[p.pk]), {"archivo": subida("x.mov")})
    assert "grabacion.mov" in contexto.contexto_guion(p)["assets"]


def test_subida_disponible_aunque_marketing_este_apagado(staff_client, media, settings):
    settings.MARKETING_ACTIVO = False
    p = pieza()
    assert staff_client.post(reverse("panel:pieza_grabacion", args=[p.pk]), {"archivo": subida()}).status_code == 302


# --- T8: doble click y regresiones de seguridad ---------------------------------------


def test_generar_doble_click_encola_una_sola_vez(staff_client, media, encolado):
    from django.core.cache import cache
    cache.clear()
    p = pieza()
    url = reverse("panel:pieza_generar", args=[p.pk])
    r1 = staff_client.post(url, **HX)
    r2 = staff_client.post(url, **HX)
    assert r1.status_code == 200 and r2.status_code == 200
    assert [e[0] for e in encolado] == ["generar"]
    assert "en curso" in r2.content.decode()


def test_archivos_con_traversal_en_el_render_da_404(staff_client, media, tmp_path):
    p = pieza()
    (media / "marketing").mkdir(parents=True, exist_ok=True)
    (media / "secreto.txt").write_text("secreto")
    RenderPieza.objects.create(pieza=p, version=1, estado=R.LISTO, archivos=["../../../secreto.txt"])
    assert staff_client.get(reverse("panel:pieza_archivo", args=[p.pk, 1, "secreto.txt"])).status_code == 404
    assert staff_client.get(reverse("panel:pieza_descargar", args=[p.pk, 1])).status_code == 404


def test_symlink_01_png_fuera_de_marketing_da_404_en_archivo_y_descargar(staff_client, media, tmp_path):
    p = pieza(formato="carrusel")
    carpeta = media / "marketing" / str(p.pk) / "1"
    carpeta.mkdir(parents=True)
    externo = media / "externo.png"
    externo.write_bytes(b"secreto")
    try:
        (carpeta / "01.png").symlink_to(externo)
    except (OSError, NotImplementedError):
        pytest.skip("sin symlinks")
    RenderPieza.objects.create(pieza=p, version=1, estado=R.LISTO, archivos=[f"marketing/{p.pk}/1/01.png"])
    assert staff_client.get(reverse("panel:pieza_archivo", args=[p.pk, 1, "01.png"])).status_code == 404
    assert staff_client.get(reverse("panel:pieza_descargar", args=[p.pk, 1])).status_code == 404


def test_archivo_por_el_tunel_sin_admin_hosts_da_404(staff_client, media, settings):
    settings.ADMIN_HOSTS = []
    p = pieza(formato="reel")
    render(p, media=media)
    url = reverse("panel:pieza_archivo", args=[p.pk, 1, "reel.mp4"])
    assert staff_client.get(url, HTTP_CF_RAY="abc").status_code == 404
    assert staff_client.get(url).status_code == 200


# --- T9: sin reels --------------------------------------------------------------------


def test_reel_sin_render_no_tiene_generar(staff_client, media):
    html = ficha(staff_client, pieza(formato="reel")).content.decode()
    assert 'data-accion="generar"' not in html and "Generar" not in html


def test_reel_viejo_se_ve_pero_sin_generar_ni_rehacer(staff_client, media):
    p = pieza(formato="reel")
    render(p, media=media)
    html = ficha(staff_client, p).content.decode()
    assert "<video controls" in html and 'data-accion="generar"' not in html and "Rehacer" not in html


def test_generar_reel_devuelve_400_y_no_encola(staff_client, media, encolado):
    p = pieza(formato="reel")
    assert staff_client.post(reverse("panel:pieza_generar", args=[p.pk])).status_code == 400
    assert encolado == [] and not RenderPieza.objects.filter(pieza=p).exists()
