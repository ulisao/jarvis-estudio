import io
import zipfile

import pytest
from django.urls import reverse

from apps.leads import brief
from apps.leads.models import Lead

pytestmark = pytest.mark.django_db

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 16

DOSSIER = {
    "resumen": "Panadería artesanal con mucho movimiento en Instagram.",
    "necesidad": "landing",
    "por_que": "No tiene web y los pedidos le llegan desordenados por DM.",
    "dolores": [{"texto": "Responden tarde los mensajes", "fuente": "https://maps.example/resena"}],
    "objeciones": ["Ya tengo Instagram"],
    "apertura": "Vi que vendés mucho por Instagram",
    "datos_para_demo": {"productos": ["pan de masa madre", "medialunas"], "horario": "Lun a Sáb 7 a 13"},
}


@pytest.fixture(autouse=True)
def _cache_limpio():
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def lead(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    lead = Lead.objects.create(
        nombre="Panadería La Espiga", rubro="panaderia", localidad="Marcos Juárez", telefono="3472 111",
        web="https://laespiga.com.ar", web_check={"exists": True, "https": True, "viewport": False},
        instagram="laespiga.mj", instagram_estado="confirmado", rating=4.7, user_rating_count=120,
        dossier=DOSSIER, motivo="Buena reputación y web vieja",
        brand_profile={"paleta": ["#F2E8D5", "#3B2A1A"], "tono": "cálido y de barrio", "fotos_utiles": [2]},
    )
    carpeta = tmp_path / "instagram" / str(lead.pk)
    carpeta.mkdir(parents=True)
    posts = []
    for i in range(3):
        (carpeta / f"{i:02d}.png").write_bytes(PNG + bytes([i]))
        posts.append(f"instagram/{lead.pk}/{i:02d}.png")
    lead.instagram_perfil = {"bio": "Pan artesanal\nMarcos Juárez", "seguidores": 1520, "posts": posts}
    lead.save()
    return lead


def test_brief_junta_lo_importante(lead):
    texto = brief.brief(lead)
    assert texto.startswith("# Brief: Panadería La Espiga")
    for esperado in [
        "landing de demo", "No tiene web y los pedidos", "Marcos Juárez", "3472 111",
        "no está adaptada al celular", "4.7 ★ (120 reseñas)", "https://instagram.com/laespiga.mj (1520 seguidores)",
        "Pan artesanal / Marcos Juárez", "Responden tarde los mensajes (https://maps.example/resena)",
        "productos: pan de masa madre, medialunas", "Ya tengo Instagram", "#F2E8D5, #3B2A1A",
        "cálido y de barrio", "Te paso 3 fotos", "Cómo trabajamos", "No inventes", "Buena reputación",
    ]:
        assert esperado in texto, esperado


def test_brief_sin_dossier_usa_el_servicio_sugerido():
    lead = Lead.objects.create(nombre="Gym Fuerza", servicio_sugerido="bot_whatsapp")
    texto = brief.brief(lead)
    assert "demo de bot de WhatsApp" in texto
    assert "Lo que investigué" not in texto and "Web:** no tiene" in texto


def test_brief_ignora_dossier_con_error_y_ig_dudoso():
    lead = Lead.objects.create(nombre="X", dossier={"error": "falló"}, instagram="x", instagram_estado="dudoso",
                               instagram_perfil={"bio": "otra cuenta"})
    texto = brief.brief(lead)
    assert "falló" not in texto and "otra cuenta" not in texto and "instagram.com" not in texto


def test_fotos_utiles_van_primero(lead):
    nombres = [p.name for p in brief.fotos(lead)]
    assert nombres == ["02.png", "00.png", "01.png"]


def test_ficha_muestra_el_brief_y_baja_md_y_fotos(staff_client, lead):
    html = staff_client.get(reverse("panel:lead_detalle", args=[lead.pk])).content.decode()
    assert "Brief para Claude" in html and "Copiar brief" in html and "Bajar fotos (3)" in html

    r = staff_client.get(reverse("panel:lead_brief", args=[lead.pk]))
    assert r.status_code == 200 and r["Content-Type"].startswith("text/markdown")
    assert 'filename="brief-panaderia-la-espiga.md"' in r["Content-Disposition"]
    assert "# Brief: Panadería La Espiga" in r.content.decode()

    r = staff_client.get(reverse("panel:lead_brief_fotos", args=[lead.pk]))
    assert r.status_code == 200
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    assert zf.namelist() == ["foto-1.png", "foto-2.png", "foto-3.png"]
    assert zf.read("foto-1.png") == PNG + bytes([2])


def test_fotos_sin_instagram_404(staff_client):
    lead = Lead.objects.create(nombre="Sin IG")
    assert staff_client.get(reverse("panel:lead_brief_fotos", args=[lead.pk])).status_code == 404


def test_brief_solo_staff(client, lead):
    r = client.get(reverse("panel:lead_brief", args=[lead.pk]))
    assert r.status_code == 302


PLAN = {
    "gancho": "Vi que en Maps te piden el horario de los domingos.",
    "guion": "Hola, soy Ulises, de acá de Marcos Juárez.",
    "preguntas": ["¿Cómo te llegan los encargos?"],
    "decisor": "La dueña atiende ella misma.",
    "cuando_ir": "Martes a las 16.",
    "senales": [{"texto": "No publica desde agosto", "fuente": "https://instagram.com/laespiga.mj"},
                {"texto": "Reseña sin responder", "fuente": "javascript:alert(1)"}],
    "no_decir": ["No hablar de precios de entrada."],
    "objeciones": [{"objecion": "Ya tengo Instagram", "respuesta": "Bárbaro, esto lo complementa."}],
    "paso_siguiente": "Mandarle una idea por WhatsApp.",
}


def test_ficha_muestra_como_entrarle(admin_client, lead):
    lead.dossier = {**DOSSIER, "abordaje": PLAN}
    lead.save()
    html = admin_client.get(reverse("panel:lead_detalle", args=[lead.pk])).content.decode()
    for esperado in ["Cómo entrarle", "Rehacer", "Para abrir la charla", PLAN["gancho"], "Los primeros 30 segundos",
                     "¿Cómo te llegan los encargos?", "La dueña atiende", "Martes a las 16.", "No publica desde agosto",
                     'href="https://instagram.com/laespiga.mj"', "No hablar de precios", "Bárbaro, esto lo complementa.",
                     "Mandarle una idea por WhatsApp.", "Brief para la demo"]:
        assert esperado in html, esperado
    assert 'href="javascript:' not in html
    # con plan, la tarjeta del dossier no repite objeciones ni apertura viejas
    assert "Vi que vendés mucho por Instagram" not in html


def test_ficha_sin_plan_ofrece_prepararlo(admin_client, lead):
    html = admin_client.get(reverse("panel:lead_detalle", args=[lead.pk])).content.decode()
    assert "Preparar la visita" in html and "investigación vieja" in html


def test_preparar_la_visita_encola(admin_client, lead, monkeypatch):
    from apps.leads import tasks

    llamadas = []
    monkeypatch.setattr(tasks.preparar_visita, "delay", lambda pk: llamadas.append(pk))
    url = reverse("panel:lead_preparar", args=[lead.pk])
    html = admin_client.post(url, HTTP_HX_REQUEST="true").content.decode()
    assert llamadas == [lead.pk] and "está investigando" in html
    html = admin_client.post(url, HTTP_HX_REQUEST="true").content.decode()
    assert llamadas == [lead.pk]


def test_preparar_la_visita_sin_presupuesto(admin_client, lead, settings):
    settings.DEMOS_TOPE_MENSUAL_USD = 0
    html = admin_client.post(reverse("panel:lead_preparar", args=[lead.pk]), HTTP_HX_REQUEST="true").content.decode()
    assert "No queda presupuesto" in html
