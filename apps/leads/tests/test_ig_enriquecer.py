"""Instagram automático de un lead (leads-ig): Apify, el CDN y las webs mockeados con respx."""

import json

import httpx
import pytest
import respx

from core import costs
from core.contracts import BudgetExceeded
from core.costs.models import ApiCost

from apps.leads import google_apify, ig_enriquecer, instagram
from apps.leads.models import Lead

CDN = "https://scontent-gru2-1.cdninstagram.com/v/t51"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32
# 8 posts, del más nuevo (post0) al más viejo (post7).
POSTS = [
    {"type": "Image", "displayUrl": f"{CDN}/post{i}.jpg", "timestamp": f"2026-10-{20 - i:02d}T12:00:00.000Z"}
    for i in range(8)
]
TITULO = "Panadería La Espiga (@laespiga.mj) • Instagram photos and videos"
HOMONIMO = "La Espiga (@panaderialaespiga) • Fotos y videos de Instagram"


def perfil_item(usuario="laespiga.mj", **campos):
    item = {
        "username": usuario,
        "fullName": "Panadería La Espiga",
        "biography": "Pan artesanal 📍 Marcos Juárez, Córdoba",
        "externalUrl": "",
        "businessCategoryName": "Bakery",
        "followersCount": 1520,
        "private": False,
        "profilePicUrlHD": f"{CDN}/perfil.jpg",
        "latestPosts": POSTS,
    }
    item.update(campos)
    return item


ROSARIO = perfil_item("panaderialaespiga", fullName="La Espiga", biography="Panadería artesanal 🌾 Rosario, Santa Fe")


def serp(*resultados):
    return [{"organicResults": [{"url": url, "title": titulo, "description": ""} for url, titulo in resultados]}]


class Apify:
    """Perfiles por usuario (`perfiles`), la página de Google (`serp`) y el CDN."""

    def __init__(self, mock):
        self.perfiles: dict[str, dict] = {}
        self.serp = serp()
        self.fallan: set[str] = set()  # imágenes del CDN que dan 404
        self.ig = mock.post(instagram.RUN_SYNC_URL).mock(side_effect=self._perfil)
        self.google = mock.post(google_apify.RUN_SYNC_URL).mock(
            side_effect=lambda request: httpx.Response(200, json=self.serp)
        )
        self.cdn = mock.get(url__startswith=CDN).mock(side_effect=self._imagen)
        self.mock = mock

    def _perfil(self, request):
        item = self.perfiles.get(json.loads(request.content)["usernames"][0])
        return httpx.Response(200, json=[item] if item else [])

    def _imagen(self, request):
        if str(request.url) in self.fallan:
            return httpx.Response(404)
        return httpx.Response(200, content=PNG, headers={"content-type": "image/png"})

    def leidos(self):
        return [json.loads(c.request.content)["usernames"][0] for c in self.ig.calls]


@pytest.fixture(autouse=True)
def sin_pillow(monkeypatch):
    """Las fotos de prueba no son imágenes reales: sin Pillow se guardan tal cual (fpdf2 lo instala)."""
    from apps.leads import instagram

    monkeypatch.setattr(instagram, "_Image", None)


@pytest.fixture(autouse=True)
def media(settings, tmp_path, db):
    settings.APIFY_TOKEN = "token-ficticio"
    settings.MEDIA_ROOT = tmp_path
    settings.IG_CANDIDATOS_MAX = 1
    return tmp_path


@pytest.fixture
def apify():
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as mock:
        yield Apify(mock)


def nuevo_lead(**campos):
    datos = {
        "nombre": "Panadería La Espiga",
        "rubro": "gastronomía",
        "localidad": "Marcos Juárez, Córdoba",
        "telefono": "03472 42-1234",
        "types": ["Panadería"],
        "web_check": {"exists": False, "checked_at": "2026-10-25T05:00:00+00:00"},
    }
    datos.update(campos)
    return Lead.objects.create(**datos)


def conceptos():
    return sorted(ApiCost.objects.filter(proveedor="apify").values_list("concepto", flat=True))


# --- de dónde sale el usuario ---------------------------------------------------------------


def test_la_web_del_comercio_enlaza_su_instagram_y_no_se_paga_google(apify, media):
    lead = nuevo_lead(
        web="https://laespiga.com.ar",
        web_check={"exists": True, "url": "https://laespiga.com.ar", "instagram": ["laespiga.mj"]},
    )
    apify.perfiles["laespiga.mj"] = perfil_item()
    r = ig_enriquecer.enriquecer(lead.pk)
    assert (r.estado, r.fuente, r.usuario, r.nombre) == ("confirmado", "web", "laespiga.mj", "Panadería La Espiga")
    assert not apify.google.called
    lead.refresh_from_db()
    assert (lead.instagram, lead.instagram_estado) == ("laespiga.mj", "confirmado")
    perfil = lead.instagram_perfil
    assert perfil["fuente"] == "web" and perfil["nombre"] == "Panadería La Espiga" and perfil["seguidores"] == 1520
    assert perfil["bio"].startswith("Pan artesanal") and perfil["categoria"] == "Bakery" and perfil["actualizado"]
    assert "enlace propio" in perfil["senales"] and perfil["puntos"] >= 65
    assert perfil["foto_perfil"] == f"instagram/perfiles/{lead.pk}.png"
    assert (media / perfil["foto_perfil"]).read_bytes() == PNG
    assert perfil["posts"] == [f"instagram/{lead.pk}/{i:02d}.png" for i in range(6)]
    assert all((media / p).is_file() for p in perfil["posts"])
    assert apify.cdn.call_count == 7  # la foto de perfil y los 6 posts más nuevos
    assert conceptos() == ["instagram_profile"]


def test_la_ficha_de_maps_tiene_el_instagram_como_web(apify):
    lead = nuevo_lead(web="https://www.instagram.com/laespiga.mj/")
    apify.perfiles["laespiga.mj"] = perfil_item(externalUrl="https://laespiga.com.ar/")
    r = ig_enriquecer.enriquecer(lead.pk)
    assert (r.estado, r.fuente) == ("confirmado", "maps")
    assert not apify.google.called
    lead.refresh_from_db()
    assert lead.web == "https://www.instagram.com/laespiga.mj/"  # solo se completa una web vacía


def test_sin_enlace_busca_en_google_y_valida_el_mejor(apify):
    lead = nuevo_lead()
    apify.serp = serp(("https://www.instagram.com/laespiga.mj/", TITULO), ("https://www.instagram.com/panaderialaespiga/", HOMONIMO))
    apify.perfiles.update({"laespiga.mj": perfil_item(), "panaderialaespiga": ROSARIO})
    r = ig_enriquecer.enriquecer(lead.pk)
    assert (r.estado, r.fuente, r.usuario) == ("confirmado", "google", "laespiga.mj")
    consulta = json.loads(apify.google.calls.last.request.content)["queries"]
    assert consulta == '"Panadería La Espiga" Marcos Juárez site:instagram.com'
    assert apify.leidos() == ["laespiga.mj"]  # IG_CANDIDATOS_MAX = 1: un solo perfil pago
    assert conceptos() == ["google_search", "instagram_profile"]


def test_un_chequeo_de_web_viejo_sin_instagram_se_repite_antes_de_pagar_google(apify):
    apify.mock.get("https://laespiga.com.ar").mock(
        return_value=httpx.Response(200, html='<html><body><a href="https://instagram.com/laespiga.mj">IG</a></body></html>')
    )
    # Chequeado antes de leads-ig: el dict no tiene la clave "instagram".
    lead = nuevo_lead(web="https://laespiga.com.ar", web_check={"exists": True, "url": "https://laespiga.com.ar", "status": 200})
    apify.perfiles["laespiga.mj"] = perfil_item()
    r = ig_enriquecer.enriquecer(lead.pk)
    assert (r.estado, r.fuente) == ("confirmado", "web")
    assert not apify.google.called
    lead.refresh_from_db()
    assert lead.web_check["instagram"] == ["laespiga.mj"]


def test_si_lo_que_enlaza_la_web_no_es_el_comercio_busca_en_google(apify):
    lead = nuevo_lead(
        web="https://laespiga.com.ar",
        web_check={"exists": True, "url": "https://laespiga.com.ar", "instagram": ["pixel.agencia"]},
    )
    apify.perfiles["pixel.agencia"] = perfil_item(
        "pixel.agencia",
        fullName="Pixel | Agencia Digital",
        biography="Diseño web y redes para marcas 🚀 Rosario",
        businessCategoryName="Advertising/Marketing",
    )
    apify.serp = serp(("https://www.instagram.com/laespiga.mj/", TITULO))
    apify.perfiles["laespiga.mj"] = perfil_item()
    r = ig_enriquecer.enriquecer(lead.pk)
    assert (r.estado, r.fuente, r.usuario) == ("confirmado", "google", "laespiga.mj")
    assert apify.leidos() == ["pixel.agencia", "laespiga.mj"]
    lead.refresh_from_db()
    assert lead.instagram_perfil["descartados"][0]["usuario"] == "pixel.agencia"


def test_un_homonimo_de_otra_ciudad_no_deja_usuario(apify):
    lead = nuevo_lead()
    apify.serp = serp(("https://www.instagram.com/panaderialaespiga/", HOMONIMO))
    apify.perfiles["panaderialaespiga"] = ROSARIO
    r = ig_enriquecer.enriquecer(lead.pk)
    assert r.estado == "no_encontrado" and r.usuario == ""
    lead.refresh_from_db()
    assert (lead.instagram, lead.instagram_estado) == ("", "no_encontrado")
    assert lead.instagram_perfil["descartados"][0]["usuario"] == "panaderialaespiga"
    assert lead.instagram_perfil["motivo"] and lead.instagram_perfil["actualizado"]
    assert not apify.cdn.called  # sin fotos de una cuenta ajena


def test_dudoso_guarda_el_usuario_y_las_fotos_para_mirarlo(apify):
    lead = nuevo_lead()
    apify.serp = serp(("https://www.instagram.com/laespiga.oficial/", "La Espiga (@laespiga.oficial) • Instagram"))
    apify.perfiles["laespiga.oficial"] = perfil_item(
        "laespiga.oficial", fullName="La Espiga", biography="Pan de masa madre", externalUrl="https://laespiga.com.ar/"
    )
    r = ig_enriquecer.enriquecer(lead.pk)
    assert r.estado == "dudoso"
    lead.refresh_from_db()
    assert (lead.instagram, lead.instagram_estado) == ("laespiga.oficial", "dudoso")
    assert len(lead.instagram_perfil["posts"]) == 6
    assert lead.web == ""  # con un dudoso no se toca la web


def test_google_sin_perfiles_no_paga_ninguno(apify):
    lead = nuevo_lead()
    apify.serp = serp(("https://www.instagram.com/p/C1abc/", "Panadería La Espiga on Instagram"))
    r = ig_enriquecer.enriquecer(lead.pk)
    assert r.estado == "no_encontrado"
    assert not apify.ig.called
    lead.refresh_from_db()
    assert lead.instagram_estado == "no_encontrado" and "Google" in lead.instagram_perfil["motivo"]


def test_lee_hasta_ig_candidatos_max(apify, settings):
    apify.serp = serp(("https://www.instagram.com/panaderialaespiga/", HOMONIMO), ("https://www.instagram.com/laespiga.mj/", TITULO))
    apify.perfiles.update({"laespiga.mj": perfil_item(), "panaderialaespiga": ROSARIO})
    assert ig_enriquecer.enriquecer(nuevo_lead().pk).estado == "no_encontrado"
    settings.IG_CANDIDATOS_MAX = 2
    r = ig_enriquecer.enriquecer(nuevo_lead().pk)
    assert (r.estado, r.usuario) == ("confirmado", "laespiga.mj")
    assert apify.leidos() == ["panaderialaespiga", "panaderialaespiga", "laespiga.mj"]


def test_cuenta_privada_encontrada_en_google_se_descarta(apify):
    lead = nuevo_lead()
    apify.serp = serp(("https://www.instagram.com/laespiga.mj/", TITULO))
    apify.perfiles["laespiga.mj"] = perfil_item(private=True)
    assert ig_enriquecer.enriquecer(lead.pk).estado == "no_encontrado"
    lead.refresh_from_db()
    assert lead.instagram_perfil["descartados"] == [{"usuario": "laespiga.mj", "motivo": "cuenta privada"}]


# --- idempotencia y manual --------------------------------------------------------------------


def test_ya_buscado_se_saltea_salvo_forzar(apify):
    lead = nuevo_lead(web_check={"exists": True, "url": "https://laespiga.com.ar", "instagram": ["laespiga.mj"]})
    apify.perfiles["laespiga.mj"] = perfil_item()
    ig_enriquecer.enriquecer(lead.pk)
    r = ig_enriquecer.enriquecer(lead.pk)
    assert (r.estado, r.usuario) == ("salteado", "laespiga.mj")
    assert apify.ig.call_count == 1
    forzado = ig_enriquecer.enriquecer(lead.pk, forzar=True)  # confirmado: se relee sin validar ni buscar
    assert forzado.estado == "confirmado" and apify.ig.call_count == 2 and not apify.google.called


def test_manual_confirma_sin_validar(apify):
    lead = nuevo_lead()
    apify.perfiles["otra.cuenta"] = perfil_item("otra.cuenta", fullName="Otra Cosa", biography="Nada que ver · Rosario")
    r = ig_enriquecer.enriquecer(lead.pk, usuario="@Otra.Cuenta")
    assert (r.estado, r.fuente, r.usuario, r.puntos) == ("confirmado", "manual", "otra.cuenta", None)
    assert not apify.google.called
    lead.refresh_from_db()
    assert (lead.instagram, lead.instagram_estado, lead.instagram_perfil["fuente"]) == ("otra.cuenta", "confirmado", "manual")


def test_manual_de_una_cuenta_que_no_existe(apify):
    lead = nuevo_lead()
    r = ig_enriquecer.enriquecer(lead.pk, usuario="fantasma")
    assert r.estado == "no_encontrado"
    lead.refresh_from_db()
    assert (lead.instagram, lead.instagram_estado) == ("", "no_encontrado")
    assert lead.instagram_perfil["descartados"] == [{"usuario": "fantasma", "motivo": "no existe"}]


def test_manual_privada_queda_confirmada_sin_fotos(apify):
    lead = nuevo_lead()
    apify.perfiles["cerrada"] = perfil_item("cerrada", private=True)
    r = ig_enriquecer.enriquecer(lead.pk, usuario="cerrada")
    assert (r.estado, r.privada) == ("confirmado", True)
    lead.refresh_from_db()
    assert lead.instagram_perfil["privada"] is True and lead.instagram_perfil["posts"] == []
    assert not apify.cdn.called


def test_manual_sin_presupuesto_deja_el_usuario_guardado(apify, monkeypatch):
    # Tenía otra cuenta (dudosa) ya buscada: lo visto de esa cuenta no puede quedar con el usuario nuevo.
    lead = nuevo_lead(
        instagram="otra.cuenta",
        instagram_estado="dudoso",
        instagram_perfil={"usuario": "otra.cuenta", "posts": ["instagram/1/00.png"], "actualizado": "2026-10-01"},
    )
    monkeypatch.setattr(costs, "allow", lambda *a, **k: False)
    with pytest.raises(BudgetExceeded):
        ig_enriquecer.enriquecer(lead.pk, usuario="laespiga.mj")
    lead.refresh_from_db()
    assert (lead.instagram, lead.instagram_estado, lead.instagram_perfil) == ("laespiga.mj", "confirmado", {})
    assert not ig_enriquecer.ya_enriquecido(lead)  # la próxima lo vuelve a leer


def test_sin_presupuesto_no_toca_el_lead(apify, monkeypatch):
    lead = nuevo_lead()
    monkeypatch.setattr(costs, "allow", lambda *a, **k: False)
    with pytest.raises(BudgetExceeded):
        ig_enriquecer.enriquecer(lead.pk)
    lead.refresh_from_db()
    assert (lead.instagram, lead.instagram_estado, lead.instagram_perfil) == ("", "", {})
    assert not apify.google.called


def test_lead_que_no_existe():
    assert ig_enriquecer.enriquecer(999).estado == "no_existe"


def test_la_migracion_confirma_los_instagram_cargados_a_mano():
    from importlib import import_module

    from django.apps import apps

    migracion = import_module("apps.leads.migrations.0006_lead_instagram_estado_perfil")
    cargado, vacio = nuevo_lead(instagram="cafe.racer"), nuevo_lead()
    migracion.confirmar_los_cargados_a_mano(apps, None)
    cargado.refresh_from_db()
    vacio.refresh_from_db()
    assert (cargado.instagram_estado, vacio.instagram_estado) == ("confirmado", "")
    assert not ig_enriquecer.ya_enriquecido(cargado)  # la corrida o /ig lo vuelven a leer, sin validar


def test_cambiar_de_cuenta_limpia_el_perfil_de_marca(apify):
    lead = nuevo_lead(instagram="vieja", instagram_estado="dudoso", brand_profile={"tono": "x"})
    apify.serp = serp(("https://www.instagram.com/laespiga.mj/", TITULO))
    apify.perfiles["laespiga.mj"] = perfil_item()
    ig_enriquecer.enriquecer(lead.pk)
    lead.refresh_from_db()
    assert (lead.instagram, lead.brand_profile) == ("laespiga.mj", {})


# --- web y fotos ------------------------------------------------------------------------------


def test_la_web_del_perfil_pasa_a_ser_la_del_lead_y_se_chequea(apify):
    apify.mock.get("https://laespiga.com.ar/").mock(
        return_value=httpx.Response(200, html="<html><head><meta name='viewport'></head><body>hola</body></html>")
    )
    lead = nuevo_lead()
    apify.serp = serp(("https://www.instagram.com/laespiga.mj/", TITULO))
    apify.perfiles["laespiga.mj"] = perfil_item(externalUrl="https://laespiga.com.ar/")
    r = ig_enriquecer.enriquecer(lead.pk)
    assert r.web_nueva == "https://laespiga.com.ar/"
    lead.refresh_from_db()
    assert lead.web == "https://laespiga.com.ar/"
    assert lead.web_check["url"] == "https://laespiga.com.ar/" and lead.web_check["status"] == 200


@pytest.mark.parametrize("web_perfil", ["https://wa.me/5493472421234", "https://instagram.com/otra", "javascript:alert(1)"])
def test_webs_del_perfil_que_no_son_un_sitio_no_se_usan(apify, web_perfil):
    lead = nuevo_lead()
    apify.serp = serp(("https://www.instagram.com/laespiga.mj/", TITULO))
    apify.perfiles["laespiga.mj"] = perfil_item(externalUrl=web_perfil)
    assert ig_enriquecer.enriquecer(lead.pk).web_nueva == ""
    lead.refresh_from_db()
    assert lead.web == ""


def test_imagenes_fuera_del_cdn_no_se_bajan(apify):
    lead = nuevo_lead()
    apify.serp = serp(("https://www.instagram.com/laespiga.mj/", TITULO))
    apify.perfiles["laespiga.mj"] = perfil_item(
        profilePicUrlHD="https://evil.example/perfil.jpg",
        latestPosts=[{"displayUrl": "http://169.254.169.254/latest/meta-data", "timestamp": "2026-10-01"}],
    )
    assert ig_enriquecer.enriquecer(lead.pk).estado == "confirmado"
    lead.refresh_from_db()
    assert (lead.instagram_perfil["foto_perfil"], lead.instagram_perfil["posts"]) == ("", [])


def test_si_fallan_fotos_sigue_con_las_siguientes(apify):
    apify.fallan = {f"{CDN}/post1.jpg", f"{CDN}/post3.jpg"}
    lead = nuevo_lead()
    apify.serp = serp(("https://www.instagram.com/laespiga.mj/", TITULO))
    apify.perfiles["laespiga.mj"] = perfil_item()
    ig_enriquecer.enriquecer(lead.pk)
    lead.refresh_from_db()
    assert len(lead.instagram_perfil["posts"]) == 6  # post0, 2, 4, 5, 6 y 7
