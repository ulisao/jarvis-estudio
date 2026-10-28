"""8.F1: validador del HTML de la landing, manifiesto compartido con diseno.mjs y referencias de inspo/."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from apps.factory import landing_html as lh
from core.contracts.fakes import minimal_landing_html

ROOT = Path(__file__).resolve().parents[3]
LANDING = ROOT / "templates_repo" / "landing"
SRCS = ["fotos/ig/00.jpg", "fotos/ig/03.png"]


def good(extra_head: str = "", extra_body: str = "", **kw) -> str:
    return (
        '<!doctype html><html lang="es-AR"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="robots" content="noindex"><title>Café Sol</title>'
        f"{extra_head}</head><body><h1>Café Sol</h1>"
        '<img src="fotos/ig/00.jpg" alt="a"><img src="./fotos/ig/03.png" alt="b">'
        f"{extra_body}</body></html>"
    )


def check(html, **kw):
    return lh.validate_landing_html(html, SRCS, **kw)


def test_html_valido_pasa_sin_cambios():
    html = good()
    out, errors = check(html)
    assert errors == [] and out == html


def test_fake_minimo_es_valido():
    html = minimal_landing_html(SRCS, "Café Sol")
    assert check(html)[1] == []


def test_noindex_faltante_se_inyecta_y_no_es_error():
    html = good().replace('<meta name="robots" content="noindex">', "")
    out, errors = check(html)
    assert errors == []
    assert lh.NOINDEX_META in out and out.count("noindex") == 1
    assert check(out)[1] == []


def test_noindex_sin_head_crea_head():
    out = lh.inject_noindex('<html lang="es"><body>x</body></html>')
    assert out.startswith('<html lang="es"><head>' + lh.NOINDEX_META)


def test_robots_distinto_de_noindex_se_corrige():
    html = good().replace("content=\"noindex\"", "content=\"index,follow\"")
    out, errors = check(html)
    assert errors == [] and lh.NOINDEX_META in out


def test_vacio():
    assert check("")[1] == ["el HTML está vacío"]
    assert check("   ")[1] == ["el HTML está vacío"]


def test_peso_maximo():
    html = good(extra_body="<p>" + "a" * lh.MAX_HTML_BYTES + "</p>")
    assert any("1,5 MB" in e for e in check(html)[1])


@pytest.mark.parametrize(
    "mutar, fragmento",
    [
        (lambda h: h.replace(' lang="es-AR"', ""), 'lang="es"'),
        (lambda h: h.replace(' lang="es-AR"', ' lang="en"'), 'lang="es"'),
        (lambda h: h.replace("<title>Café Sol</title>", ""), "<title>"),
        (lambda h: h.replace("<title>Café Sol</title>", "<title>  </title>"), "<title>"),
        (lambda h: h.replace('<meta name="viewport" content="width=device-width, initial-scale=1">', ""), "viewport"),
        (lambda h: h.replace("<body>", "<body><p>[COMPLETAR]</p>"), "[COMPLETAR]"),
        (lambda h: h.replace("<body>", "").replace("</body>", ""), "<body>"),
        (lambda h: h[: h.index("</body>")], "se cortó antes de </html>"),
        (lambda h: h.replace("</html>", ""), "se cortó antes de </html>"),
        (lambda h: h.replace("<!doctype html>", ""), "<!doctype html>"),
    ],
)
def test_reglas_basicas(mutar, fragmento):
    errors = check(mutar(good()))[1]
    assert any(fragmento in e for e in errors), errors


def test_script_src_externo_o_local_es_error():
    for src in ("https://cdn.example.com/x.js", "app.js"):
        errors = check(good(extra_body=f'<script src="{src}"></script>'))[1]
        assert any("<script src>" in e for e in errors), src
    # La CSP del preview no deja correr JavaScript: un <script> inline también es error.
    errors = check(good(extra_body="<script>document.title='x'</script>"))[1]
    assert any("<script>" in e and "JavaScript" in e for e in errors)


@pytest.mark.parametrize(
    "fragmento_html, error",
    [
        ('<base href="https://evil.example/">', "<base>"),
        ('<meta http-equiv="refresh" content="0;url=https://evil.example">', "refresh"),
        ('<meta http-equiv="Refresh" content="5">', "refresh"),
        ('<a href="javascript:alert(1)">x</a>', "javascript:"),
        ('<a href=" JaVaScRiPt:alert(1)">x</a>', "javascript:"),
        ('<a href="java\tscript:alert(1)">x</a>', "javascript:"),
        ('<img src="fotos/ig/00.jpg" alt="a" onerror="alert(1)">', "onerror"),
        ('<div onclick="x()">x</div>', "onclick"),
        ('<object data="fotos/ig/00.jpg"></object>', "<object>"),
        ('<embed src="fotos/ig/00.jpg">', "<embed>"),
        ('<button formaction="https://evil.example/x">x</button>', "formaction"),
        ('<svg><a xlink:href="javascript:alert(1)"><text>x</text></a></svg>', "javascript:"),
    ],
)
def test_construcciones_peligrosas_son_error(fragmento_html, error):
    errors = check(good(extra_body=fragmento_html))[1]
    assert any(error in e for e in errors), errors


def test_fuentes_de_google_si_otros_links_no():
    fonts = (
        '<link rel="preconnect" href="https://fonts.googleapis.com">'
        '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
        '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter&display=swap">'
    )
    assert check(good(extra_head=fonts))[1] == []
    bad = check(good(extra_head='<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/x.css">'))[1]
    assert any("<link> externo" in e for e in bad)
    bad = check(good(extra_head='<link rel="stylesheet" href="style.css">'))[1]
    assert any("no existe en el build" in e for e in bad)


def test_css_inline_import_y_url():
    ok = '<style>@import url("https://fonts.googleapis.com/css2?family=Inter");.a{background:url(fotos/ig/00.jpg)}.b{background:url(data:image/png;base64,AAA)}</style>'
    assert check(good(extra_head=ok))[1] == []
    bad = check(good(extra_head="<style>.a{background:url(https://evil.com/x.png)}</style>"))[1]
    assert any("CSS" in e and "evil.com" in e for e in bad)
    bad = check(good(extra_head="<style>.a{background:url(fotos/otra.jpg)}</style>"))[1]
    assert any("no recibiste" in e for e in bad)
    bad = check(good(extra_body='<div style="background:url(//evil.com/x.png)"></div>'))[1]
    assert any("evil.com" in e for e in bad)


def test_imagenes_solo_las_recibidas():
    errors = check(good(extra_body='<img src="fotos/ig/99.jpg">'))[1]
    assert any("no recibiste" in e and "99.jpg" in e for e in errors)
    errors = check(good(extra_body='<img src="https://images.unsplash.com/x.jpg">'))[1]
    assert any("externo" in e for e in errors)
    errors = check(good(extra_body='<img srcset="fotos/ig/00.jpg 1x, https://x.com/y.jpg 2x" src="fotos/ig/00.jpg">'))[1]
    assert any("x.com" in e for e in errors)
    assert check(good(extra_body='<img src="/fotos/ig/00.jpg?v=1">'))[1] == []  # ruta absoluta del sitio
    assert check(good(extra_body='<img src="data:image/svg+xml;utf8,<svg/>">'))[1] == []


def test_form_action_externo():
    errors = check(good(extra_body='<form action="https://formspree.io/f/x"></form>'))[1]
    assert any("<form action>" in e for e in errors)
    assert check(good(extra_body="<form></form>"))[1] == []


def test_iframe_solo_maps_embed_con_direccion():
    maps = '<iframe src="https://www.google.com/maps?q=San+Martin+123&output=embed"></iframe>'
    assert check(good(extra_body=maps), has_direccion=True)[1] == []
    sin_dir = check(good(extra_body=maps), has_direccion=False)[1]
    assert any("sin dirección" in e for e in sin_dir)
    otro = check(good(extra_body='<iframe src="https://www.youtube.com/embed/x"></iframe>'), has_direccion=True)[1]
    assert any("<iframe> no permitido" in e for e in otro)
    sin_embed = check(good(extra_body='<iframe src="https://www.google.com/maps?q=x"></iframe>'), has_direccion=True)[1]
    assert any("<iframe> no permitido" in e for e in sin_embed)


def test_whatsapp_solo_con_numero_real():
    link = '<a href="https://wa.me/5493472421234">WhatsApp</a>'
    assert check(good(extra_body=link), has_whatsapp=True)[1] == []
    sin_tel = check(good(extra_body=link), has_whatsapp=False)[1]
    assert any("no tiene teléfono" in e for e in sin_tel)
    for falso in ("https://wa.me/", "https://wa.me/NUMERO", "https://wa.me/123"):
        errors = check(good(extra_body=f'<a href="{falso}">x</a>'), has_whatsapp=True)[1]
        assert any("sin número real" in e for e in errors), falso
    # links normales a sitios externos no son "recursos"
    assert check(good(extra_body='<a href="https://instagram.com/cafesol">ig</a>'))[1] == []


def test_errores_sin_duplicados():
    errors = check(good(extra_body='<img src="x.jpg"><img src="x.jpg">'))[1]
    assert len(errors) == len(set(errors))


# --- manifiesto compartido con diseno.mjs ---------------------------------------------


def test_manifiesto_consistente_con_las_carpetas_de_stock():
    m = lh.load_manifest()
    juegos = set(m["juego_de_fotos"].values()) | {j for lst in m["subjuegos_por_familia"].values() for j, _ in lst}
    carpetas = {p.name for p in (LANDING / "public" / "fotos").iterdir() if p.is_dir()}
    assert juegos == carpetas
    for juego in juegos:
        assert [src for src, _ in lh.stock_photos(juego)] == [f"fotos/{juego}/{n}" for n in lh.STOCK_FILES]


def test_manifiesto_regex_compilan_y_claves_existen():
    m = lh.load_manifest()
    for clave, pattern in m["rubros"]:
        re.compile(pattern)
        assert clave in m["tema_por_rubro"] and clave in m["juego_de_fotos"]
    for lst in m["subjuegos_por_familia"].values():
        for _, pattern in lst:
            re.compile(pattern)


@pytest.mark.parametrize(
    "rubro, clave, juego",
    [
        ("Panadería y confitería", "gastronomia", "panaderia"),
        ("Cafetería", "gastronomia", "cafe"),
        ("Hamburguesería", "gastronomia", "hamburgueseria"),
        ("Heladería", "gastronomia", "heladeria"),
        ("Restaurante", "gastronomia", "restaurante"),
        ("Bar", "gastronomia", "bar"),
        ("Cervecería", "generico", "bar"),
        ("Veterinaria", "veterinaria", "veterinaria"),
        ("Peluquería", "estetica", "estetica"),
        ("Suplementos deportivos", "tiendas", "suplementos"),
        ("Mueblería", "tiendas", "muebleria"),
        ("Regalería", "tiendas", "regaleria"),
        ("Bazar", "tiendas", "bazar"),
        ("Ferretería", "ferreteria", "ferreteria"),
        ("Taller mecánico", "taller", "taller"),
        ("Estudio jurídico", "abogados", "abogados"),
        ("Gimnasio", "gimnasio", "gimnasio"),
        ("Algo raro", "generico", "generico"),
        ("", "generico", "generico"),
        ("[COMPLETAR]", "generico", "generico"),
    ],
)
def test_resolucion_igual_que_diseno_mjs(rubro, clave, juego):
    # Los mismos casos están en templates_repo/landing/test/diseno.test.mjs (test del manifiesto).
    assert lh.resolve_rubro(rubro) == clave
    assert lh.resolve_juego(clave, rubro) == juego


def test_tema_valido_del_perfil_o_default_del_rubro():
    assert lh.resolve_tema({"tema": "oscuro"}, "gastronomia") == "oscuro"
    assert lh.resolve_tema({"tema": "inventado"}, "gastronomia") == "calido"
    assert lh.resolve_tema({}, "gimnasio") == "oscuro"
    assert lh.resolve_tema(None, "rubro-desconocido") == "profesional"


# --- referencias --------------------------------------------------------------------


def test_estilos_md_real_se_parsea_en_6_temas():
    refs = lh.referencias_por_tema((ROOT / "inspo" / "ESTILOS.md").read_text(encoding="utf-8"))
    assert set(refs) == {"oscuro", "editorial", "calido", "color", "profesional", "tipografico"}
    for tema, paths in refs.items():
        assert paths, tema
        for rel in paths:
            assert (ROOT / "inspo" / rel).is_file(), rel


def test_reference_images_prefiere_el_rubro_y_respeta_el_limite(settings, tmp_path):
    inspo = tmp_path / "inspo"
    (inspo / "gimnasio").mkdir(parents=True)
    (inspo / "ropa").mkdir()
    for rel in ("ropa/01-a.webp", "ropa/02-b.webp", "gimnasio/01-c.webp", "gimnasio/02-d.webp"):
        (inspo / rel).write_bytes(rel.encode())
    (inspo / "ESTILOS.md").write_text(
        "# Estilos\n\n## 1. Oscuro (`oscuro`)\n\n- **Referencias:**\n  - `ropa/01-a.webp`\n  - `ropa/02-b.webp`\n"
        "  - `gimnasio/01-c.webp`\n  - `gimnasio/02-d.webp`\n  - `gimnasio/99-falta.webp`\n\n## 2. Otro (`color`)\n  - `ropa/01-a.webp`\n",
        encoding="utf-8",
    )
    settings.INSPO_DIR = inspo
    got = lh.reference_images("oscuro", "gimnasio")
    assert got == [b"gimnasio/01-c.webp", b"gimnasio/02-d.webp", b"ropa/01-a.webp"]
    assert lh.reference_images("oscuro", "gimnasio", limit=2) == got[:2]
    assert lh.reference_images("tipografico", "gimnasio") == []


def test_reference_images_sin_inspo_es_vacio(settings, tmp_path):
    settings.INSPO_DIR = tmp_path / "no-existe"
    assert lh.reference_images("oscuro", "gimnasio") == []


def test_fotos_json_es_json_valido():
    assert json.loads((LANDING / "fotos.json").read_text(encoding="utf-8"))["rubros"]
