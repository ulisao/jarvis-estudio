import pytest
from django.urls import reverse

from apps.leads.models import Interaction, Lead

pytestmark = pytest.mark.django_db


@pytest.fixture
def leads():
    a = Lead.objects.create(nombre="Alfa", status="sugerido", rubro="panaderia", score=85,
                            servicio_sugerido="landing", motivo="No tiene web", telefono="3472 111",
                            web="", instagram="alfa")
    b = Lead.objects.create(nombre="Beta", status="contactado", rubro="gimnasio", score=40,
                            servicio_sugerido="bot_whatsapp")
    c = Lead.objects.create(nombre="Gamma", status="nuevo", rubro="panaderia", score=None)
    return a, b, c


def test_tablero_agrupa_por_estado(staff_client, leads):
    r = staff_client.get(reverse("panel:leads"))
    html = r.content.decode()
    assert r.status_code == 200
    assert "Alfa" in html and "Beta" in html and "Gamma" in html
    cols = {c["status"]: c for c in r.context["columnas"]}
    assert [l.nombre for l in cols["sugerido"]["leads"]] == ["Alfa"]
    assert cols["descartado"]["total"] == 0


def test_tabla_filtra_por_rubro_score_y_servicio(staff_client, leads):
    url = reverse("panel:leads")
    r = staff_client.get(url, {"vista": "tabla", "rubro": "panaderia"})
    assert {l.nombre for l in r.context["leads"]} == {"Alfa", "Gamma"}
    r = staff_client.get(url, {"vista": "tabla", "score_min": "50"})
    assert {l.nombre for l in r.context["leads"]} == {"Alfa"}
    r = staff_client.get(url, {"vista": "tabla", "score_max": "50"})
    assert {l.nombre for l in r.context["leads"]} == {"Beta"}
    r = staff_client.get(url, {"vista": "tabla", "servicio": "bot_whatsapp"})
    assert {l.nombre for l in r.context["leads"]} == {"Beta"}


def test_filtros_invalidos_no_rompen(staff_client, leads):
    r = staff_client.get(reverse("panel:leads"), {"vista": "tabla", "score_min": "abc"})
    assert r.status_code == 200 and len(r.context["leads"]) == 3


def test_ficha_muestra_datos(staff_client, leads):
    a, *_ = leads
    Interaction.objects.create(lead=a, kind="nota", text="Hablé con el dueño")
    html = staff_client.get(reverse("panel:lead_detalle", args=[a.pk])).content.decode()
    for esperado in ["Alfa", "85", "No tiene web", "3472 111", "Hablé con el dueño"]:
        assert esperado in html


def test_ficha_inexistente_404(staff_client):
    assert staff_client.get(reverse("panel:lead_detalle", args=[999])).status_code == 404


def test_cambiar_estado_htmx_registra_interaccion(staff_client, leads):
    a, *_ = leads
    r = staff_client.post(reverse("panel:lead_estado", args=[a.pk]), {"status": "contactar"},
                          HTTP_HX_REQUEST="true")
    a.refresh_from_db()
    assert r.status_code == 200 and a.status == "contactar"
    assert Interaction.objects.filter(lead=a, kind="estado").count() == 1
    assert "<html" not in r.content.decode()


def test_estado_invalido_se_rechaza(staff_client, leads):
    a, *_ = leads
    r = staff_client.post(reverse("panel:lead_estado", args=[a.pk]), {"status": "inventado"})
    a.refresh_from_db()
    assert r.status_code == 400 and a.status == "sugerido"


def test_descartar(staff_client, leads):
    a, *_ = leads
    staff_client.post(reverse("panel:lead_descartar", args=[a.pk]), HTTP_HX_REQUEST="true")
    a.refresh_from_db()
    assert a.status == "descartado"


def test_agregar_nota_crea_interaccion(staff_client, leads):
    a, *_ = leads
    r = staff_client.post(reverse("panel:lead_nota", args=[a.pk]), {"texto": "Volver a llamar"},
                          HTTP_HX_REQUEST="true")
    assert r.status_code == 200
    assert Interaction.objects.filter(lead=a, kind="nota", text="Volver a llamar").exists()
    assert "Volver a llamar" in r.content.decode()


def test_nota_vacia_no_crea(staff_client, leads):
    a, *_ = leads
    r = staff_client.post(reverse("panel:lead_nota", args=[a.pk]), {"texto": "  "})
    assert r.status_code == 400 and not Interaction.objects.filter(lead=a).exists()


def test_acciones_solo_post(staff_client, leads):
    a, *_ = leads
    assert staff_client.get(reverse("panel:lead_descartar", args=[a.pk])).status_code == 405


def test_acciones_requieren_staff(client, leads):
    a, *_ = leads
    assert client.post(reverse("panel:lead_descartar", args=[a.pk])).status_code == 302
    a.refresh_from_db()
    assert a.status == "sugerido"


def test_rubros_del_filtro_sin_repetidos(staff_client):
    # El orden por defecto (score, id) se metía en el DISTINCT y repetía rubros.
    from apps.leads.models import Lead

    Lead.objects.create(nombre="A", rubro="Ferretería", score=90)
    Lead.objects.create(nombre="B", rubro="Ferretería", score=40)
    Lead.objects.create(nombre="C", rubro="Bazar", score=70)
    r = staff_client.get(reverse("panel:leads"))
    assert r.context["rubros"] == ["Bazar", "Ferretería"]


# --- Instagram (leads-ig) ------------------------------------------------------------------

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 16


@pytest.fixture
def con_instagram(settings, tmp_path):
    """Un lead con su Instagram confirmado: foto de perfil y 6 posts guardados en MEDIA_ROOT."""
    settings.MEDIA_ROOT = tmp_path
    lead = Lead.objects.create(nombre="Panadería La Espiga", instagram="laespiga.mj", instagram_estado="confirmado")
    (tmp_path / "instagram" / "perfiles").mkdir(parents=True)
    (tmp_path / "instagram" / "perfiles" / f"{lead.pk}.png").write_bytes(PNG)
    (tmp_path / "instagram" / str(lead.pk)).mkdir()
    posts = []
    for i in range(6):
        (tmp_path / "instagram" / str(lead.pk) / f"{i:02d}.png").write_bytes(PNG)
        posts.append(f"instagram/{lead.pk}/{i:02d}.png")
    lead.instagram_perfil = {
        "usuario": "laespiga.mj", "nombre": "Panadería La Espiga", "bio": "Pan artesanal\nMarcos Juárez",
        "web": "https://laespiga.com.ar/", "categoria": "Bakery", "seguidores": 1520, "privada": False,
        "foto_perfil": f"instagram/perfiles/{lead.pk}.png", "posts": posts, "fuente": "google", "puntos": 85,
        "senales": ["nombre 1.00", "localidad"], "descartados": [], "actualizado": "2026-10-29T05:00:00+00:00",
    }
    lead.save()
    return lead


def foto_url(lead, archivo):
    return reverse("panel:lead_instagram_foto", args=[lead.pk, archivo])


def test_ficha_muestra_el_instagram_con_la_grilla(staff_client, con_instagram):
    html = staff_client.get(reverse("panel:lead_detalle", args=[con_instagram.pk])).content.decode()
    assert 'href="https://www.instagram.com/laespiga.mj/"' in html and "Confirmado" in html
    assert "Pan artesanal<br>Marcos Juárez" in html and "Bakery" in html and "1520 seguidores" in html
    assert 'href="https://laespiga.com.ar/"' in html
    assert foto_url(con_instagram, "perfil") in html
    assert html.count('class="ig-grid__foto"') == 6
    assert all(foto_url(con_instagram, f"{i:02d}.png") in html for i in range(6))
    assert "Google" in html and "85 puntos" in html


def test_ficha_dudoso_dice_como_corregirlo(staff_client, con_instagram):
    Lead.objects.filter(pk=con_instagram.pk).update(instagram_estado="dudoso")
    html = staff_client.get(reverse("panel:lead_detalle", args=[con_instagram.pk])).content.decode()
    assert "Dudoso" in html and f"/ig {con_instagram.pk} @usuario" in html


def test_ficha_no_encontrado_y_sin_buscar(staff_client):
    nada = Lead.objects.create(
        nombre="Gamma", instagram_estado="no_encontrado",
        instagram_perfil={"fuente": "google", "motivo": "Google no trajo ningún perfil",
                          "descartados": [{"usuario": "otra.cuenta", "puntos": 30}], "actualizado": "x"},
    )
    html = staff_client.get(reverse("panel:lead_detalle", args=[nada.pk])).content.decode()
    assert "No encontrado" in html and "Google no trajo ningún perfil" in html and "@otra.cuenta (30)" in html
    assert 'class="ig-grid' not in html
    pendiente = Lead.objects.create(nombre="Delta")
    html = staff_client.get(reverse("panel:lead_detalle", args=[pendiente.pk])).content.decode()
    assert "Sin buscar" in html and f"/ig {pendiente.pk}" in html


def test_la_web_del_perfil_solo_se_enlaza_si_es_http(staff_client, con_instagram):
    perfil = {**con_instagram.instagram_perfil, "web": "javascript:alert(1)"}
    Lead.objects.filter(pk=con_instagram.pk).update(instagram_perfil=perfil)
    html = staff_client.get(reverse("panel:lead_detalle", args=[con_instagram.pk])).content.decode()
    assert "javascript:alert" not in html


def test_las_fotos_no_se_sirven_sin_login(client, con_instagram):
    assert client.get(foto_url(con_instagram, "00.png")).status_code == 302


def test_las_fotos_no_se_sirven_a_quien_no_es_staff(user_client, con_instagram):
    assert user_client.get(foto_url(con_instagram, "00.png")).status_code == 302


def test_las_fotos_se_sirven_a_staff(staff_client, con_instagram):
    r = staff_client.get(foto_url(con_instagram, "00.png"))
    assert r.status_code == 200 and r["Content-Type"] == "image/png"
    assert b"".join(r.streaming_content) == PNG
    assert staff_client.get(foto_url(con_instagram, "perfil")).status_code == 200


def test_solo_las_fotos_del_perfil_guardado(staff_client, con_instagram, tmp_path):
    (tmp_path / "instagram" / str(con_instagram.pk) / "07.png").write_bytes(PNG)  # huérfana: no está en el perfil
    assert staff_client.get(foto_url(con_instagram, "07.png")).status_code == 404
    assert staff_client.get(foto_url(con_instagram, "secreto.txt")).status_code == 404
    otro = Lead.objects.create(nombre="Otro")
    assert staff_client.get(foto_url(otro, "perfil")).status_code == 404


def test_una_ruta_trucada_en_el_perfil_no_sale_de_media(staff_client, con_instagram, tmp_path):
    (tmp_path / "secreto.png").write_bytes(b"no")
    perfil = {**con_instagram.instagram_perfil, "foto_perfil": "instagram/../secreto.png"}
    Lead.objects.filter(pk=con_instagram.pk).update(instagram_perfil=perfil)
    assert staff_client.get(foto_url(con_instagram, "perfil")).status_code == 404


def test_demo_del_lead_se_sirve_aislada(staff_client, db, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    (tmp_path / "demos" / "1").mkdir(parents=True)
    (tmp_path / "demos" / "1" / "index.html").write_text("<!doctype html><html>demo</html>")
    lead = Lead.objects.create(nombre="Roble", score=90, demo={"estado": "lista", "archivo": "demos/1/index.html"},
                               dossier={"resumen": "Mueblería", "necesidad": "landing", "dolores": []})
    r = staff_client.get(reverse("panel:lead_demo", args=[lead.pk]))
    assert r.status_code == 200 and b"demo" in r.content
    assert r["Content-Security-Policy"] == "sandbox allow-scripts"
    ficha = staff_client.get(reverse("panel:lead_detalle", args=[lead.pk]))
    assert "Dossier" in ficha.content.decode() and reverse("panel:lead_demo", args=[lead.pk]) in ficha.content.decode()


def test_demo_inexistente_o_fuera_de_la_carpeta_da_404(staff_client, db, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    (tmp_path / "secreto.html").write_text("x")
    lead = Lead.objects.create(nombre="X", demo={"estado": "lista", "archivo": "demos/../secreto.html"})
    assert staff_client.get(reverse("panel:lead_demo", args=[lead.pk])).status_code == 404
