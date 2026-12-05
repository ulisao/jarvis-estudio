"""S2: `importar_adjuntos` con los dos paquetes (zip A plan, zip B redes)."""

import zipfile
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command

from apps.archivos.models import Adjunto
from apps.estudio.models import PiezaContenido

pytestmark = pytest.mark.django_db


def escribir(base: Path, rel: str, datos: bytes = b"x"):
    ruta = base / rel
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(datos)


def arbol_plan(base: Path):
    escribir(base, "CALENDARIO.md")
    escribir(base, "00_Perfil_y_destacadas/destacada_Demos.png")
    escribir(base, "2026-11-10_Mar_Carrusel_Presentacion/02.png", b"2")
    escribir(base, "2026-11-10_Mar_Carrusel_Presentacion/01.png", b"1")
    escribir(base, "2026-11-10_Mar_Carrusel_Presentacion/caption.txt", "Mi caption ñ".encode())
    escribir(base, "2026-11-10_Mar_Carrusel_Presentacion/frase_para_historia.txt", b"frase")
    escribir(base, "2026-11-14_Sab_Historias_Presentacion/01.png")
    escribir(base, "2026-11-12_Jue_Reel_Demo_breve/RS1.mp4", b"video")
    escribir(base, "2026-11-12_Jue_Reel_Demo_breve/caption.txt", b"cap reel")
    escribir(base, "2026-11-12_Jue_Reel_Demo_breve/subtitulos.srt", b"1")
    escribir(base, "2026-11-12_Jue_Reel_Demo_breve/guion_y_tomas.md", b"g")
    escribir(base, "2026-12-24_Jue_Post_Sin_Match/01.png")


def arbol_redes(base: Path):
    escribir(base, "out/LEEME.md")
    escribir(base, "out/carruseles/C1/01.png")
    escribir(base, "out/carruseles/C1/caption.txt", b"cap C1")
    escribir(base, "out/reels/R1/R1.mp4", b"v")
    escribir(base, "out/reels/R1/R1_caption.txt", b"cap R1")
    escribir(base, "out/historias/H1.png")
    escribir(base, "out/historias/H1_texto_complementario.txt", b"t")
    escribir(base, "out/secuencias/S1/01.png")
    escribir(base, "out/secuencias/S1/texto_complementario.txt", b"t")
    escribir(base, "out/destacadas/IA.png")


@pytest.fixture
def catalogo(db):
    for clave, formato in [("plan-2026-11-10-carrusel-presentacion", "carrusel"),
                           ("plan-2026-11-14-historia-presentacion", "historia"),
                           ("redes-C1", "carrusel"), ("redes-H1", "historia"), ("redes-S1", "historia")]:
        PiezaContenido.objects.create(idea=clave, clave_catalogo=clave, formato=formato, estado="programado")


def correr(*rutas):
    out = StringIO()
    call_command("importar_adjuntos", *map(str, rutas), stdout=out)
    return out.getvalue()


def nombres(clave):
    p = PiezaContenido.objects.get(clave_catalogo=clave)
    return list(Adjunto.objects.filter(object_id=p.pk).order_by("orden").values_list("nombre", flat=True))


def test_plan_carpeta(media, catalogo, tmp_path):
    arbol_plan(tmp_path / "plan")
    salida = correr(tmp_path / "plan")
    assert nombres("plan-2026-11-10-carrusel-presentacion") == ["01.png", "02.png", "caption.txt", "frase_para_historia.txt"]
    assert nombres("plan-2026-11-14-historia-presentacion") == ["01.png"]  # "Historias" plural
    p = PiezaContenido.objects.get(clave_catalogo="plan-2026-11-10-carrusel-presentacion")
    assert p.caption == "Mi caption ñ"
    assert "2026-12-24_Jue_Post_Sin_Match" in salida and "sin pieza" in salida
    assert "Perfil" in salida and "destacadas" in salida.lower()
    assert not Adjunto.objects.filter(nombre="destacada_Demos.png").exists()


def test_reel_se_crea(media, catalogo, tmp_path):
    arbol_plan(tmp_path / "plan")
    correr(tmp_path / "plan")
    r = PiezaContenido.objects.get(clave_catalogo="plan-2026-11-12-reel-demo-breve")
    assert (r.formato, r.estado, str(r.fecha), r.caption) == ("reel", "programado", "2026-11-12", "cap reel")
    assert nombres("plan-2026-11-12-reel-demo-breve") == ["guion_y_tomas.md", "RS1.mp4", "subtitulos.srt", "caption.txt"] or \
        sorted(nombres("plan-2026-11-12-reel-demo-breve")) == sorted(["RS1.mp4", "caption.txt", "guion_y_tomas.md", "subtitulos.srt"])


def test_redes_zip(media, catalogo, tmp_path):
    arbol_redes(tmp_path / "src")
    zpath = tmp_path / "baretta_redes_30_dias.zip"
    with zipfile.ZipFile(zpath, "w") as z:
        for f in (tmp_path / "src").rglob("*"):
            if f.is_file():
                z.write(f, f.relative_to(tmp_path / "src").as_posix())
    salida = correr(zpath)
    assert nombres("redes-C1") == ["01.png", "caption.txt"]
    assert PiezaContenido.objects.get(clave_catalogo="redes-C1").caption == "cap C1"
    assert nombres("redes-H1") == ["H1.png", "H1_texto_complementario.txt"]
    assert nombres("redes-S1") == ["01.png", "texto_complementario.txt"]
    r1 = PiezaContenido.objects.get(clave_catalogo="redes-R1")
    assert (r1.formato, r1.estado, r1.caption) == ("reel", "programado", "cap R1")
    assert nombres("redes-R1") == ["R1.mp4", "R1_caption.txt"]
    assert "destacadas" in salida.lower()


def test_zip_con_tildes_sin_flag_utf8_en_el_indice(media, catalogo, tmp_path):
    """Zips de Windows/Mac: el header local marca UTF-8 y el índice central no (BadZipFile "differ")."""
    arbol_redes(tmp_path / "src")
    zpath = tmp_path / "redes.zip"
    with zipfile.ZipFile(zpath, "w") as z:
        for f in (tmp_path / "src").rglob("*"):
            if f.is_file():
                z.write(f, f.relative_to(tmp_path / "src").as_posix())
        z.writestr("out/destacadas/Empezá.png", b"x")
        z.writestr("out/destacadas/Qo.png", b"y")  # se vuelve un nombre cp437 real (ñ = 0xA4)
    data = bytearray(zpath.read_bytes().replace(b"Qo.png", b"\xa4o.png"))
    cd = data.find(b"PK\x01\x02")  # como el zip real: el índice central trae "Empez+í" (bytes rotos)
    data[cd:] = data[cd:].replace(b"Empez\xc3\xa1", b"Empez+\xa1")
    i = data.find(b"PK\x01\x02")
    while i != -1:  # apaga el bit 11 (UTF-8) solo en el índice central
        data[i + 9] &= ~0x08 & 0xFF  # flags en offset 8-9; bit 11 = 0x08 del byte alto
        i = data.find(b"PK\x01\x02", i + 4)
    zpath.write_bytes(bytes(data))
    salida = correr(zpath)
    assert nombres("redes-C1") == ["01.png", "caption.txt"]
    assert "destacadas" in salida.lower()


def test_caption_no_pisa_existente(media, catalogo, tmp_path):
    PiezaContenido.objects.filter(clave_catalogo="redes-C1").update(caption="Mío")
    arbol_redes(tmp_path / "src")
    correr(tmp_path / "src")
    assert PiezaContenido.objects.get(clave_catalogo="redes-C1").caption == "Mío"


def test_idempotente(media, catalogo, tmp_path):
    arbol_plan(tmp_path / "plan")
    arbol_redes(tmp_path / "redes")
    correr(tmp_path / "plan", tmp_path / "redes")
    total, piezas = Adjunto.objects.count(), PiezaContenido.objects.count()
    salida = correr(tmp_path / "plan", tmp_path / "redes")
    assert (Adjunto.objects.count(), PiezaContenido.objects.count()) == (total, piezas)
    assert "archivos adjuntados: 0" in salida


def test_resumen(media, catalogo, tmp_path):
    arbol_plan(tmp_path / "plan")
    salida = correr(tmp_path / "plan")
    assert "piezas encontradas: 2" in salida and "creadas: 1" in salida
    assert "archivos adjuntados: 9" in salida and "carpetas sin pieza: 1" in salida


def test_ruta_inexistente(media, catalogo, tmp_path):
    from django.core.management.base import CommandError
    with pytest.raises(CommandError):
        correr(tmp_path / "nada")


def test_archivo_demasiado_grande_se_saltea(media, catalogo, tmp_path):
    escribir(tmp_path, "out/carruseles/C1/01.png", b"0" * (1024 * 1024 + 1))
    salida = correr(tmp_path)
    assert nombres("redes-C1") == [] and "omitidos: 1" in salida


def test_zip_sobre_el_tope_total_se_rechaza(media, catalogo, tmp_path, monkeypatch):
    from django.core.management.base import CommandError

    from apps.archivos.management.commands import importar_adjuntos as mod
    monkeypatch.setattr(mod, "ADJUNTOS_IMPORT_MAX_GB", 1500 / 1024**3)
    z = tmp_path / "grande.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("out/carruseles/C1/01.png", b"0" * 1000)
        zf.writestr("out/carruseles/C1/02.png", b"0" * 1000)
    with pytest.raises(CommandError, match="descomprimido"):
        correr(z)
    assert Adjunto.objects.count() == 0


def test_zip_bajo_el_tope_anda(media, catalogo, tmp_path):
    z = tmp_path / "ok.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("out/carruseles/C1/01.png", b"1")
    correr(z)
    assert nombres("redes-C1") == ["01.png"]


def test_carpeta_ignora_symlinks(media, catalogo, tmp_path):
    import os
    escribir(tmp_path, "out/carruseles/C1/01.png", b"1")
    secreto = tmp_path / "fuera.png"
    secreto.write_bytes(b"secreto")
    destino = tmp_path / "out/carruseles/C1/02.png"
    try:
        os.symlink(secreto, destino)
    except (OSError, NotImplementedError):
        pytest.skip("sin symlinks en este sistema")
    correr(tmp_path / "out")
    assert nombres("redes-C1") == ["01.png"]
