"""/ig (5.T1): parseo, búsqueda de lead, lock, tarea de análisis y errores."""

from datetime import datetime, timezone

import pytest

from apps.bot import ig_text
from apps.bot.router import router
from apps.bot.tasks import analyze_instagram
from apps.bot.testing import FakeOwnerBot, callback_update, command_update
from core.contracts import registry
from core.contracts.fakes import FakeInstagramSource, FakeLeadRepository, FakeLLMClient, FakeNotifier
from core.contracts.ports import BudgetExceeded, InstagramError
from core.contracts.types import BrandProfile, InstagramPost, InstagramProfile, PlaceData

NOW = datetime(2026, 10, 15, 15, 0, tzinfo=timezone.utc)

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("tg_settings", "fabrica_on")]


def add_lead(repo, nombre, localidad="Rafaela"):
    return repo.upsert_from_place(PlaceData(place_id=f"pid_{nombre}", nombre=nombre, rubro="Ferretería", localidad=localidad))


def profile(user="ferre.lopez"):
    return InstagramProfile(
        usuario=user,
        bio="Ferretería de barrio",
        posts=[InstagramPost("https://img/1", "Ofertas de abril"), InstagramPost("https://img/2", "")],
    )


@pytest.fixture(autouse=True)
def clear_cache():
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def repo():
    r = FakeLeadRepository(now=NOW)
    with registry.override("lead_repository", r):
        yield r


@pytest.fixture
def notifier():
    n = FakeNotifier()
    with registry.override("notifier", n):
        yield n


@pytest.fixture
def source():
    s = FakeInstagramSource(profiles={"ferre.lopez": profile()}, private={"cerrada"})
    with registry.override("instagram_source", s):
        yield s


@pytest.fixture
def llm():
    brand = BrandProfile(
        paleta=["#1F3A5F", "#F2B134"], estilo_fotos="Fotos cálidas", tono="cercano", destacados=["Herramientas"]
    )
    c = FakeLLMClient(brand=brand)
    with registry.override("llm_client", c):
        yield c


@pytest.fixture
def bot():
    return FakeOwnerBot()


@pytest.fixture
def env(repo, notifier, source, llm):
    return repo


def cmd(text, bot):
    return router.dispatch(command_update(text), bot=bot)


def press(data, bot, message_id=55):
    return router.dispatch(callback_update(data, message_id=message_id), bot=bot)


def datas(buttons):
    return [b.callback_data for row in buttons or [] for b in row]


# --- parseo ----------------------------------------------------------------------


@pytest.mark.parametrize("args", ["", "@ferre.lopez", "12"])
def test_faltan_argumentos(env, bot, args, source):
    cmd(f"/ig {args}", bot)
    assert bot.sent[-1]["text"].startswith("Uso: /ig <lead> @usuario")
    assert source.calls == []


def test_por_id(env, bot, notifier, source):
    lead = add_lead(env, "Ferretería López")
    cmd(f"/ig {lead.id} @Ferre.Lopez", bot)
    assert bot.sent[0]["text"] == f"📸 Analizando @ferre.lopez para Ferretería López… (~USD 0,03)".replace("_", "\\_")
    assert env.get(lead.id).instagram == "ferre.lopez"
    assert [c[0] for c in source.calls] == ["fetch", "download_images"]
    assert env.get(lead.id).brand_profile["tono"] == "cercano"


def test_id_con_numeral(env, bot, notifier):
    lead = add_lead(env, "Panadería Sol")
    cmd(f"/ig #{lead.id} @ferre.lopez", bot)
    assert env.get(lead.id).instagram == "ferre.lopez"
    assert notifier.last.text.startswith("📸 Perfil de marca de *Panadería Sol*")


def test_por_texto_unico(env, bot, notifier):
    lead = add_lead(env, "Ferretería López")
    cmd("/ig Ferretería López @ferre.lopez", bot)
    assert env.get(lead.id).instagram == "ferre.lopez"
    assert notifier.sent


def test_url_como_ultimo_token(env, bot, notifier):
    lead = add_lead(env, "Ferretería López")
    cmd(f"/ig {lead.id} https://www.instagram.com/ferre.lopez/?hl=es", bot)
    assert env.get(lead.id).instagram == "ferre.lopez"
    assert "Perfil de marca" in notifier.last.text


@pytest.mark.parametrize("raw", ["@a-b", "https://instagram.com/p/XYZ/", "@" + "a" * 31])
def test_usuario_invalido_no_cuesta(env, bot, source, llm, raw):
    lead = add_lead(env, "Ferretería López")
    cmd(f"/ig {lead.id} {raw}", bot)
    assert "no parece un usuario de Instagram" in bot.sent[-1]["text"]
    assert source.calls == [] and llm.calls == []
    assert env.get(lead.id).instagram == ""


def test_lead_inexistente_y_sin_resultados(env, bot, source):
    cmd("/ig 999 @ferre.lopez", bot)
    assert "No existe el lead #999" in bot.sent[-1]["text"]
    cmd("/ig Nadie Aca @ferre.lopez", bot)
    assert "No encontré leads con «Nadie Aca»" in bot.sent[-1]["text"]
    assert source.calls == []


# --- varios resultados -------------------------------------------------------------


def test_varios_resultados_botones_y_pick(env, bot, notifier, source):
    a = add_lead(env, "Ferretería López", "Rafaela")
    b = add_lead(env, "Ferretería Sur", "Sunchales")
    cmd("/ig Ferretería @ferre.lopez", bot)
    msg = bot.sent[-1]
    assert "Encontré 2 leads" in msg["text"]
    assert datas(msg["buttons"]) == [f"ig:pick:{a.id}:ferre.lopez", f"ig:pick:{b.id}:ferre.lopez", "ig:no"]
    assert source.calls == []  # nada se gasta sin elegir

    press(f"ig:pick:{b.id}:ferre.lopez", bot)
    assert bot.edited[-1]["text"].startswith("📸 Analizando")
    assert bot.edited[-1]["buttons"] is None
    assert env.get(b.id).instagram == "ferre.lopez"
    assert env.get(a.id).instagram == ""
    assert "Perfil de marca de *Ferretería Sur*" in notifier.last.text


def test_cancelar(env, bot, source):
    press("ig:no", bot)
    assert "cancelado" in bot.edited[-1]["text"]
    assert source.calls == []


def test_boton_invalido_o_lead_borrado(env, bot, source):
    press("ig:pick:x:ferre.lopez", bot)
    press("ig:pick:999:ferre.lopez", bot)
    assert source.calls == []


# --- lock ----------------------------------------------------------------------------


def test_doble_toque_no_cobra_dos_veces(env, bot, notifier, source, llm):
    a = add_lead(env, "Ferretería López")
    add_lead(env, "Ferretería Sur")
    press(f"ig:pick:{a.id}:ferre.lopez", bot)
    press(f"ig:pick:{a.id}:ferre.lopez", bot)
    assert [c[0] for c in source.calls].count("fetch") == 1
    assert len(llm.calls) == 1
    assert len(notifier.sent) == 1


def test_comando_repetido_no_cobra_dos_veces(env, bot, notifier, source):
    lead = add_lead(env, "Ferretería López")
    cmd(f"/ig {lead.id} @ferre.lopez", bot)
    cmd(f"/ig {lead.id} @ferre.lopez", bot)
    assert [c[0] for c in source.calls].count("fetch") == 1
    assert "Ya estoy analizando" in bot.sent[-1]["text"]


# --- tarea: camino feliz ---------------------------------------------------------------


def test_tarea_contenido_y_contexto(env, notifier, source, llm):
    lead = add_lead(env, "Ferretería López")
    msg_id = analyze_instagram(lead.id, "ferre.lopez", 55)
    assert msg_id == notifier.last.message_id
    ctx = llm.calls[-1][1]["lead_context"]
    assert ctx == {
        "nombre": "Ferretería López",
        "rubro": "Ferretería",
        "localidad": "Rafaela",
        "bio": "Ferretería de barrio",
        "captions": ["Ofertas de abril"],
    }
    assert llm.calls[-1][1]["n_imagenes"] == 2
    text = notifier.last.text
    assert text.startswith("📸 Perfil de marca de *Ferretería López* (@ferre.lopez)")
    assert "Paleta: 🟦 `#1F3A5F` 🟧 `#F2B134`" in text
    assert "Tono: cercano" in text
    assert "Estilo de fotos: Fotos cálidas" in text
    assert "Destacados: Herramientas" in text
    assert f"/armar landing {lead.id}" in text
    assert env.get(lead.id).brand_profile["paleta"] == ["#1F3A5F", "#F2B134"]


# --- tarea: errores ----------------------------------------------------------------------


def test_error_cuenta_privada(env, notifier, llm):
    lead = add_lead(env, "Ferretería López")
    env.set_instagram(lead.id, "cerrada")
    analyze_instagram(lead.id, "cerrada")
    assert "es una cuenta privada" in notifier.last.text
    assert llm.calls == []
    assert env.get(lead.id).instagram == "cerrada"
    assert env.get(lead.id).brand_profile == {}


def test_error_no_existe(env, notifier):
    lead = add_lead(env, "Ferretería López")
    env.set_instagram(lead.id, "fantasma")
    analyze_instagram(lead.id, "fantasma")
    assert "No encontré la cuenta @fantasma" in notifier.last.text
    assert env.get(lead.id).instagram == "fantasma"


def test_error_sin_presupuesto(env, notifier, llm):
    lead = add_lead(env, "Ferretería López")
    with registry.override("instagram_source", FakeInstagramSource(profiles={"ferre.lopez": profile()}, budget_exceeded=True)):
        analyze_instagram(lead.id, "ferre.lopez")
    assert "Sin presupuesto este mes" in notifier.last.text


def test_error_sin_presupuesto_en_llm(env, notifier, source):
    lead = add_lead(env, "Ferretería López")
    with registry.override("llm_client", FakeLLMClient(budget_exceeded=True)):
        analyze_instagram(lead.id, "ferre.lopez")
    assert "Sin presupuesto este mes" in notifier.last.text


def test_error_instagram_generico_sin_detalles(env, notifier):
    lead = add_lead(env, "Ferretería López")

    class Boom(FakeInstagramSource):
        def fetch(self, usuario):
            raise InstagramError("token=SECRETO123")

    with registry.override("instagram_source", Boom()):
        analyze_instagram(lead.id, "ferre.lopez")
    assert "No pude leer @ferre.lopez" in notifier.last.text
    assert "SECRETO" not in notifier.last.text


def test_error_llm_amplio(env, notifier, source):
    lead = add_lead(env, "Ferretería López")

    class Boom(FakeLLMClient):
        def analyze_brand(self, lead_context, imagenes):
            raise RuntimeError("clave sk-ant-SECRETA")

    with registry.override("llm_client", Boom()):
        analyze_instagram(lead.id, "ferre.lopez")
    assert "falló el análisis" in notifier.last.text
    assert "SECRETA" not in notifier.last.text


def test_error_libera_el_lock_para_reintentar(env, bot, notifier, source):
    lead = add_lead(env, "Ferretería López")
    cmd(f"/ig {lead.id} @cerrada", bot)
    assert "cuenta privada" in notifier.last.text
    cmd(f"/ig {lead.id} @cerrada", bot)
    assert [c[0] for c in source.calls].count("fetch") == 2


def test_budget_exceeded_es_instagram_agnostico():
    assert "Sin presupuesto" in ig_text.error_text("x", BudgetExceeded("fake"))


# --- /help y colores -----------------------------------------------------------------------


def test_help_lista_ig(env, bot):
    cmd("/help", bot)
    assert "/ig — " in bot.sent[-1]["text"]


@pytest.mark.parametrize(
    "color, square",
    [("#FF0000", "🟥"), ("#00AA00", "🟩"), ("#1F3A5F", "🟦"), ("#FFFFFF", "⬜"), ("#000000", "⬛"), ("#8B4513", "🟫"), ("#800080", "🟪")],
)
def test_color_square(color, square):
    assert ig_text.color_square(color) == square


# --- 6.T1: fotos para la landing -------------------------------------------------------------


@pytest.fixture
def photos():
    from core.contracts.fakes import FakeInstagramPhotoStore

    s = FakeInstagramPhotoStore()
    with registry.override("instagram_photo_store", s):
        yield s


def test_guarda_fotos_en_el_orden_que_recibe_analyze_brand(env, notifier, source, llm, photos):
    lead = add_lead(env, "Ferretería López")
    analyze_instagram(lead.id, "ferre.lopez", 55)
    assert photos.photos[lead.id] == [b"fake-image:https://img/1", b"fake-image:https://img/2"]
    assert llm.calls[-1][1]["n_imagenes"] == len(photos.photos[lead.id])
    assert ig_text.PHOTOS_SAVE_FAILED not in notifier.last.text


def test_falla_guardar_fotos_no_rompe_y_avisa(env, notifier, source, llm):
    class Boom:
        def save_instagram_photos(self, lead_id, images):
            raise OSError("disco lleno secreto-123")

        def instagram_photos(self, lead_id):
            return []

    lead = add_lead(env, "Ferretería López")
    with registry.override("instagram_photo_store", Boom()):
        analyze_instagram(lead.id, "ferre.lopez", 55)
    text = notifier.last.text
    assert text.startswith("📸 Perfil de marca")
    assert ig_text.PHOTOS_SAVE_FAILED in text
    assert "secreto-123" not in text
    assert env.get(lead.id).brand_profile["paleta"] == ["#1F3A5F", "#F2B134"]


def test_sin_imagenes_no_llama_a_guardar(env, notifier, llm, photos):
    lead = add_lead(env, "Ferretería López")
    photos.photos[lead.id] = [b"previa"]
    empty = InstagramProfile(usuario="vacia", bio="", posts=[])
    with registry.override("instagram_source", FakeInstagramSource(profiles={"vacia": empty})):
        analyze_instagram(lead.id, "vacia", 55)
    assert photos.photos[lead.id] == [b"previa"]
    assert ig_text.PHOTOS_SAVE_FAILED not in notifier.last.text


def test_linea_de_fotos_utiles_solo_si_hay(env, notifier, source, photos):
    lead = add_lead(env, "Ferretería López")
    with registry.override("llm_client", FakeLLMClient(brand=BrandProfile(paleta=["#1F3A5F"], fotos_utiles=[0, 1]))):
        analyze_instagram(lead.id, "ferre.lopez", 55)
    assert "📸 2 fotos sirven para la landing" in notifier.last.text
    with registry.override("llm_client", FakeLLMClient(brand=BrandProfile(paleta=["#1F3A5F"], fotos_utiles=[0]))):
        analyze_instagram(lead.id, "ferre.lopez", 55)
    assert "📸 1 foto sirve para la landing" in notifier.last.text
    with registry.override("llm_client", FakeLLMClient(brand=BrandProfile(paleta=["#1F3A5F"]))):
        analyze_instagram(lead.id, "ferre.lopez", 55)
    assert "sirve" not in notifier.last.text and "sirven" not in notifier.last.text
