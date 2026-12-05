import io
from pathlib import Path

import pytest

from core.contracts import conformance, registry
from core.contracts.ports import InstagramPhotoStore

from apps.leads import instagram_photos as mod
from apps.leads.instagram_photos import (
    MAX_PHOTOS,
    MAX_RAW_BYTES,
    DjangoInstagramPhotoStore,
    detect_extension,
)

JPEG = b"\xff\xd8\xff\xe0" + b"0" * 20
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20
WEBP = b"RIFF\x10\x00\x00\x00WEBPVP8 " + b"0" * 10


@pytest.fixture
def store(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    return DjangoInstagramPhotoStore()


def _dirs(tmp_path):
    return sorted(p.name for p in (tmp_path / "instagram").iterdir())


@pytest.mark.parametrize("check", conformance.INSTAGRAM_PHOTO_STORE_CHECKS, ids=lambda f: f.__name__)
def test_conformidad(store, check):
    check(store)


def test_cumple_el_protocol(store):
    assert isinstance(store, InstagramPhotoStore)


def test_registry_usa_la_real_si_se_configura(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.JARVIS_PORTS = {"instagram_photo_store": "apps.leads.instagram_photos.DjangoInstagramPhotoStore"}
    registry.reset()
    try:
        assert isinstance(registry.get_instagram_photo_store(), DjangoInstagramPhotoStore)
    finally:
        registry.reset()


@pytest.mark.parametrize(
    "data,ext", [(JPEG, "jpg"), (PNG, "png"), (WEBP, "webp"), (b"basura", "jpg"), (b"", "jpg")]
)
def test_detect_extension(data, ext):
    assert detect_extension(data) == ext


def test_guarda_en_media_root_con_nombre_numerado(store, tmp_path):
    rel = store.save_instagram_photos(7, [JPEG, PNG, WEBP])
    assert [r.replace("\\", "/") for r in rel] == [
        "instagram/7/00.jpg",
        "instagram/7/01.png",
        "instagram/7/02.webp",
    ]
    assert store.instagram_photos(7) == [str(tmp_path / r) for r in rel]
    assert all(Path(p).is_absolute() and Path(p).is_file() for p in store.instagram_photos(7))
    assert Path(store.instagram_photos(7)[0]).read_bytes() == JPEG


def test_maximo_nueve_fotos(store):
    rel = store.save_instagram_photos(1, [JPEG] * 12)
    assert MAX_PHOTOS == 9 and len(rel) == 9 and len(store.instagram_photos(1)) == 9


def test_saltea_las_demasiado_grandes(store):
    grande = JPEG + b"0" * MAX_RAW_BYTES
    rel = store.save_instagram_photos(1, [JPEG, grande, PNG])
    assert len(rel) == 2
    assert [Path(p).name for p in store.instagram_photos(1)] == ["00.jpg", "02.png"]


def test_saltea_vacias_conservando_el_indice_original(store):
    rel = store.save_instagram_photos(1, [b"", JPEG])
    assert [r.replace("\\", "/") for r in rel] == ["instagram/1/01.jpg"]


def test_tope_de_nueve_conserva_indices_originales(store):
    grande = JPEG + b"0" * MAX_RAW_BYTES
    rel = store.save_instagram_photos(1, [grande] + [JPEG] * 10)
    nombres = [Path(r).name for r in rel]
    assert nombres[0] == "01.jpg" and nombres[-1] == "08.jpg" and len(nombres) == 8


def test_indice_de_fotos_utiles_mapea_al_archivo_por_prefijo(store):
    grande = JPEG + b"0" * MAX_RAW_BYTES
    store.save_instagram_photos(1, [JPEG, grande, PNG, WEBP])
    por_indice = {int(Path(p).stem): p for p in store.instagram_photos(1)}
    assert sorted(por_indice) == [0, 2, 3]
    assert Path(por_indice[2]).read_bytes() == PNG
    assert Path(por_indice[3]).read_bytes() == WEBP


def test_reemplazo_cambia_extensiones_y_no_deja_basura(store, tmp_path):
    store.save_instagram_photos(1, [JPEG, JPEG, JPEG])
    store.save_instagram_photos(1, [PNG])
    assert [Path(p).name for p in store.instagram_photos(1)] == ["00.png"]
    assert _dirs(tmp_path) == ["1"]


def test_vaciar_borra_la_carpeta(store, tmp_path):
    store.save_instagram_photos(1, [JPEG])
    assert store.save_instagram_photos(1, []) == []
    assert not (tmp_path / "instagram" / "1").exists()


def test_falla_a_mitad_conserva_el_set_anterior(store, tmp_path, monkeypatch):
    store.save_instagram_photos(1, [JPEG, PNG])
    antes = store.instagram_photos(1)
    contenido = [Path(p).read_bytes() for p in antes]
    llamadas = []
    real = mod._write_file

    def falla_en_la_segunda(path, data):
        llamadas.append(path)
        if len(llamadas) == 2:
            raise OSError("disco lleno")
        real(path, data)

    monkeypatch.setattr(mod, "_write_file", falla_en_la_segunda)
    with pytest.raises(OSError):
        store.save_instagram_photos(1, [WEBP, WEBP, WEBP])
    assert store.instagram_photos(1) == antes
    assert [Path(p).read_bytes() for p in antes] == contenido
    assert _dirs(tmp_path) == ["1"]


def test_falla_en_el_swap_restaura(store, tmp_path, monkeypatch):
    store.save_instagram_photos(1, [JPEG, PNG])
    antes = store.instagram_photos(1)
    real = mod._move_dir
    estado = {"n": 0}

    def falla_la_segunda(src, dst):
        estado["n"] += 1
        if estado["n"] == 2:  # 1: actual -> .old ; 2: nuevo -> definitivo
            raise OSError("boom")
        real(src, dst)

    monkeypatch.setattr(mod, "_move_dir", falla_la_segunda)
    with pytest.raises(OSError):
        store.save_instagram_photos(1, [WEBP])
    monkeypatch.undo()
    assert store.instagram_photos(1) == antes
    assert _dirs(tmp_path) == ["1"]


def test_media_root_ausente_usa_default_bajo_base_dir(settings, tmp_path):
    del settings.MEDIA_ROOT
    settings.BASE_DIR = tmp_path
    assert DjangoInstagramPhotoStore().root == tmp_path / "media"


# --- Pillow (opcional) ---------------------------------------------------------


def _noise_png(size):
    from PIL import Image

    buf = io.BytesIO()
    Image.effect_noise(size, 80).convert("RGB").save(buf, "PNG")
    return buf.getvalue()


def test_pillow_achica_a_1600_y_pesa_menos_de_1mb(store):
    pytest.importorskip("PIL")
    from PIL import Image

    buf = io.BytesIO()
    Image.linear_gradient("L").resize((2400, 1800)).convert("RGB").save(buf, "PNG")
    original = buf.getvalue()
    store.save_instagram_photos(1, [original])
    (path,) = store.instagram_photos(1)
    with Image.open(path) as img:
        assert max(img.size) <= 1600
    assert Path(path).stat().st_size <= 1_000_000


def test_pillow_deja_igual_una_imagen_chica(store):
    pytest.importorskip("PIL")
    chica = _noise_png((200, 100))
    store.save_instagram_photos(1, [chica])
    assert Path(store.instagram_photos(1)[0]).read_bytes() == chica


def test_bytes_no_decodificables_se_guardan_tal_cual(store):
    store.save_instagram_photos(1, [JPEG])
    assert Path(store.instagram_photos(1)[0]).read_bytes() == JPEG

# --- foto de perfil (leads-ig) -----------------------------------------------------


def test_foto_de_perfil_aparte_de_los_posts(store, tmp_path):
    posts = store.save_instagram_photos(7, [JPEG, PNG])
    rel = store.save_foto_perfil(7, PNG)
    assert rel == "instagram/perfiles/7.png"
    assert (tmp_path / rel).read_bytes() == PNG
    store.save_instagram_photos(7, [WEBP])  # reemplazar los posts no borra la foto de perfil
    assert (tmp_path / rel).is_file()
    assert store.instagram_photos(7) == [str(tmp_path / "instagram" / "7" / "00.webp")]
    assert len(posts) == 2


def test_foto_de_perfil_reemplaza_aunque_cambie_la_extension(store, tmp_path):
    store.save_foto_perfil(7, PNG)
    store.save_foto_perfil(17, JPEG)
    assert store.save_foto_perfil(7, JPEG) == "instagram/perfiles/7.jpg"
    assert sorted(p.name for p in (tmp_path / "instagram" / "perfiles").iterdir()) == ["17.jpg", "7.jpg"]


@pytest.mark.parametrize("data", [b"", b"x" * (MAX_RAW_BYTES + 1)])
def test_foto_de_perfil_vacia_o_enorme_no_se_guarda(store, tmp_path, data):
    assert store.save_foto_perfil(7, data) == ""
    assert not (tmp_path / "instagram" / "perfiles").exists()
