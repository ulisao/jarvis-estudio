"""Contenido completo: guiones de reels, edición de video, Drive y entrega semanal (todo sin red)."""

import json
import shutil
from datetime import timedelta
from io import StringIO
from pathlib import Path

import httpx
import pytest
import respx
from django.core.management import call_command

from apps.marketing import drive as gdrive
from apps.marketing import entrega, guiones, radar, video
from apps.marketing.models import BriefSemanal, EntregaSemanal, GuionReel, RenderPieza, VideoEditado
from apps.marketing.tasks import guiones_reels_semana, procesar_videos_entrada
from core import costs
from core.contracts import registry
from core.contracts.fakes import FakeLLMClient

from .conftest import crear_pieza

pytestmark = pytest.mark.django_db

GUIONES = {
    "guiones": [
        {
            "titulo": "Tu web no es un folleto", "gancho": "¿Tu web solo dice quién sos?",
            "tomas": ["Mostrá una web vieja", "Contá qué le falta"], "cierre": "Guardalo",
            "texto_pantalla": ["Folleto ≠ web"], "plano": "selfie", "caption": "Caption 1", "duracion_s": 30,
            "por_que": "x",
        },
        {"titulo": "Qué automatizar primero", "gancho": "Empezá por esto", "tomas": ["a"], "cierre": "c",
         "caption": "Caption 2", "duracion_s": "45"},
    ]
}


# --- guiones ------------------------------------------------------------------------------------


def test_parsear_tolera_texto_alrededor_y_descarta_sin_titulo():
    texto = "Acá van:\n" + json.dumps({"guiones": [*GUIONES["guiones"], {"titulo": ""}]}) + "\nlisto"
    assert [g["titulo"] for g in guiones.parsear(texto)] == ["Tu web no es un folleto", "Qué automatizar primero"]
    assert guiones.parsear("nada") == []


def test_parsear_acepta_saltos_de_linea_en_el_caption_y_llaves_despues():
    crudo = json.dumps(GUIONES).replace('"Caption 1"', '"Línea 1\nLínea 2"')
    texto = "```json\n" + crudo + "\n```\nOtra cosa {sin json}"
    assert [g["caption"] for g in guiones.parsear(texto)][0] == "Línea 1\nLínea 2"


def test_respuesta_cortada_avisa_el_motivo(activo, notifier):
    activo.GUIONES_POR_SEMANA = 2
    activo.GUIONES_TOPE_MENSUAL_USD = 1
    fake = FakeLLMClient(responses=[json.dumps(GUIONES)[:120]])
    with registry.override("llm_client", fake):
        assert guiones.escribir_semana() == []
    assert "mal formados (la respuesta llegó cortada)" in notifier.last.text


def test_pide_lugar_para_dos_guiones_completos():
    assert guiones.MAX_TOKENS >= 6000


def test_escribe_los_guiones_de_la_semana_y_avisa(activo, notifier):
    settings = activo
    settings.GUIONES_POR_SEMANA = 2
    settings.GUIONES_TOPE_MENSUAL_USD = 1
    crear_pieza("Cuándo conviene una web", semana="banco")
    fake = FakeLLMClient(responses=[json.dumps(GUIONES)])
    with registry.override("llm_client", fake):
        ids = guiones_reels_semana.apply().get()
    assert len(ids) == 2
    g = GuionReel.objects.get(numero=1)
    assert g.titulo == "Tu web no es un folleto" and "Toma 2: Contá qué le falta" in g.guion
    assert GuionReel.objects.get(numero=2).duracion_s == 45
    _, kw = fake.calls[0]
    assert kw["model"] == "sonnet" and "Cuándo conviene una web" in kw["prompt"]
    assert "Guiones de reels de la semana" in notifier.last.text


def test_guiones_apagado_o_con_tope(activo, notifier):
    settings = activo
    settings.MARKETING_ACTIVO = False
    assert guiones.escribir_semana() == []
    settings.MARKETING_ACTIVO = True
    settings.GUIONES_TOPE_MENSUAL_USD = 1
    costs.track("anthropic:sonnet", guiones.CONCEPTO, 1)
    with registry.override("llm_client", FakeLLMClient(responses=[json.dumps(GUIONES)])):
        assert guiones.escribir_semana() == []
    assert "Tope mensual" in notifier.last.text


def test_comando_guiones_reels_fuerza_aunque_este_apagado(activo, notifier):
    activo.MARKETING_ACTIVO = False
    with registry.override("llm_client", FakeLLMClient(responses=[json.dumps(GUIONES)])):
        out = StringIO()
        call_command("guiones_reels", "--cantidad", "1", stdout=out)
    assert "Tu web no es un folleto" in out.getvalue()
    assert GuionReel.objects.count() == 1


# --- video --------------------------------------------------------------------------------------


def test_tramos_a_mantener_corta_silencios_con_margen():
    tramos = video.tramos_a_mantener(10.0, [(2.0, 4.0), (8.0, 10.0)], margen=0.1)
    assert tramos == [(0.0, 2.1), (3.9, 8.1)]
    assert video.tramos_a_mantener(5.0, []) == [(0.0, 5.0)]
    assert video.tramos_a_mantener(6.0, [(0.0, 1.5)], margen=0.1) == [(1.4, 6.0)]


def test_subtitulos_agrupan_palabras_y_escriben_srt(tmp_path):
    palabras = [video.Palabra(i * 0.5, i * 0.5 + 0.4, p) for i, p in enumerate("hola che esto es una prueba".split())]
    bloques = video.agrupar(palabras, por_sub=3)
    assert [b.texto for b in bloques] == ["hola che esto", "es una prueba"]
    video.escribir_srt(bloques, tmp_path / "s.srt")
    srt = (tmp_path / "s.srt").read_text(encoding="utf-8")
    assert "00:00:00,000 --> 00:00:01,400" in srt and "es una prueba" in srt


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="sin ffmpeg")
def test_editar_corta_silencio_pasa_a_vertical_y_subtitula(tmp_path, monkeypatch):
    import subprocess

    origen = tmp_path / "crudo.mp4"
    # 2 s de tono, 2 s de silencio, 2 s de tono; horizontal.
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=25:duration=6",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
         "-af", "volume=enable='between(t,2,4)':volume=0", "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         str(origen)],
        check=True,
    )
    monkeypatch.setattr(video, "transcribir", lambda ruta: [video.Palabra(0.1, 0.8, "Hola"), video.Palabra(0.9, 1.5, "che")])
    res = video.editar(origen, tmp_path / "out")
    assert res.duracion_final < res.duracion_original - 1
    info = video.sondear(res.editado)
    assert (info["ancho"], info["alto"]) == (1080, 1920)
    assert "Hola" in res.srt.read_text(encoding="utf-8")


def test_editar_rechaza_archivo_que_no_es_video(tmp_path):
    malo = tmp_path / "x.mp4"
    malo.write_text("no soy un video")
    with pytest.raises(video.VideoError):
        video.editar(malo, tmp_path / "out")


# --- Drive (HTTP mockeado) ----------------------------------------------------------------------


@pytest.fixture
def token(monkeypatch):
    monkeypatch.setattr(gdrive, "_token", lambda forzar=False: "tok-forzado" if forzar else "tok")


@respx.mock
def test_drive_crea_carpeta_si_no_existe(token):
    buscar = respx.get(f"{gdrive.API}/files").mock(return_value=httpx.Response(200, json={"files": []}))
    crear = respx.post(f"{gdrive.API}/files").mock(
        return_value=httpx.Response(200, json={"id": "c1", "name": "Semana", "mimeType": gdrive.CARPETA})
    )
    c = gdrive.Drive().carpeta("Semana", "raiz")
    assert c["id"] == "c1"
    assert "'raiz' in parents" in buscar.calls[0].request.url.params["q"]
    assert json.loads(crear.calls[0].request.content)["parents"] == ["raiz"]
    assert crear.calls[0].request.headers["Authorization"] == "Bearer tok"


@respx.mock
def test_drive_reintenta_con_token_nuevo_y_explica_falta_de_permiso(token):
    respx.get(f"{gdrive.API}/files").mock(side_effect=[
        httpx.Response(401),
        httpx.Response(403, json={"error": {"message": "Request had insufficient authentication scopes."}}),
    ])
    with pytest.raises(gdrive.DriveError, match="google_calendar_auth"):
        gdrive.Drive().buscar("x", None)


@respx.mock
def test_drive_sube_texto_como_google_doc(token):
    subida = respx.post(gdrive.UPLOAD).mock(return_value=httpx.Response(200, json={"id": "d1"}))
    assert gdrive.Drive().subir_texto_como_doc("Ideas", "hola ñandú", "c1")["id"] == "d1"
    cuerpo = subida.calls[0].request.content.decode()
    assert gdrive.DOC in cuerpo and "hola ñandú" in cuerpo
    assert subida.calls[0].request.url.params["uploadType"] == "multipart"


# --- entrega semanal ----------------------------------------------------------------------------


class FakeDrive:
    def __init__(self, entrada=None):
        self.carpetas: dict[tuple[str, str | None], dict] = {}
        self.docs: list[tuple[str, str, str]] = []
        self.archivos: list[tuple[str, str]] = []
        self.movidos: list[tuple[str, str]] = []
        self.entrada = list(entrada or [])

    def carpeta(self, nombre, padre=None):
        return self.carpetas.setdefault((nombre, padre), {"id": f"{padre}/{nombre}", "mimeType": gdrive.CARPETA})

    def raiz(self):
        return self.carpeta("Jarvis · Estudio Baretta")

    def link(self, archivo):
        return f"https://drive.test/{archivo['id']}"

    def subir_texto_como_doc(self, nombre, texto, padre, *, reemplazar=None):
        self.docs.append((padre, nombre, texto))
        return {"id": reemplazar or f"doc-{len(self.docs)}"}

    def subir_archivo(self, ruta, padre, nombre=None):
        self.archivos.append((padre, nombre or ruta.name))
        return {"id": f"arch-{len(self.archivos)}"}

    def listar(self, padre, *, solo_videos=False):
        return self.entrada if padre.endswith("/Entrada") else []

    def bajar(self, archivo_id, destino):
        destino.write_bytes(b"crudo")
        return destino

    def mover(self, archivo_id, de, a):
        self.movidos.append((archivo_id, a))


@pytest.fixture
def drive_on(activo, monkeypatch):
    activo.DRIVE_ACTIVO = True
    monkeypatch.setattr(gdrive, "configurado", lambda: True)
    return activo


def test_entrega_apagada_no_toca_drive(activo):
    activo.DRIVE_ACTIVO = False
    assert entrega.entregar_semana(d=FakeDrive()) is None


def test_entrega_sube_brief_ideas_guiones_y_piezas_una_sola_vez(drive_on, notifier):
    lunes = radar.lunes()
    BriefSemanal.objects.create(semana=lunes - timedelta(days=7), markdown="# Brief")  # el del domingo
    GuionReel.objects.create(semana=lunes, numero=1, titulo="Guion 1", guion="Gancho…", caption="cap")
    pieza = crear_pieza("Idea con render", caption="Caption de la pieza")
    media = Path(drive_on.MEDIA_ROOT)
    (media / "piezas").mkdir(parents=True)
    (media / "piezas" / "01.png").write_bytes(b"png")
    RenderPieza.objects.create(pieza=pieza, version=1, estado=RenderPieza.Estado.LISTO, archivos=["piezas/01.png"])
    d = FakeDrive()

    e = entrega.entregar_semana(lunes, d)
    nombres = [n for _, n, _ in d.docs]
    assert {"1 · Brief del radar", "2 · Ideas de la semana", "3 · Guiones de reels", "caption"} <= set(nombres)
    assert len(d.archivos) == 1 and d.archivos[0][1] == "01.png"
    assert e.link.startswith("https://drive.test/") and "Carpeta de la semana lista" in notifier.last.text

    entrega.entregar_semana(lunes, d)  # segunda vez: reemplaza los Docs, no duplica archivos
    assert len(d.archivos) == 1
    assert EntregaSemanal.objects.count() == 1


def test_procesa_videos_de_entrada_y_los_devuelve_editados(drive_on, notifier, monkeypatch):
    d = FakeDrive(entrada=[{"id": "v1", "name": "toma 1.mov"}])
    monkeypatch.setattr(gdrive, "Drive", lambda: d)

    def editar_falso(origen, carpeta, subtitulos=True):
        carpeta.mkdir(parents=True, exist_ok=True)
        archivos = [carpeta / n for n in ("editado.mp4", "subtitulos.srt", "transcripcion.txt")]
        for a in archivos:
            a.write_text("x")
        return video.ResultadoVideo(*archivos, texto="hola che", duracion_original=20.0, duracion_final=14.5)

    monkeypatch.setattr(video, "editar", editar_falso)
    with registry.override("llm_client", FakeLLMClient(responses=["Caption sugerido"])):
        ids = procesar_videos_entrada.apply().get()
    v = VideoEditado.objects.get(pk=ids[0])
    assert v.estado == VideoEditado.Estado.LISTO and v.caption == "Caption sugerido"
    assert [n for _, n in d.archivos] == ["toma 1-editado.mp4", "toma 1.srt"]
    assert ("v1", "None/Jarvis · Estudio Baretta/Entrada/procesados") in d.movidos
    assert "Video editado" in notifier.last.text

    d.entrada = [{"id": "v1", "name": "toma 1.mov"}]  # si quedó en Entrada, no se edita de nuevo
    assert procesar_videos_entrada.apply().get() is None
    assert VideoEditado.objects.count() == 1


def test_video_que_falla_avisa_y_no_se_reintenta(drive_on, notifier, monkeypatch):
    d = FakeDrive(entrada=[{"id": "v2", "name": "roto.mp4"}])

    def falla(*a, **k):
        raise video.VideoError("no tiene video")

    monkeypatch.setattr(video, "editar", falla)
    assert entrega.procesar_entrada(d) == []
    assert VideoEditado.objects.get().estado == VideoEditado.Estado.FALLIDO
    assert d.movidos and "No pude editar" in notifier.last.text


def test_comando_entrega_drive_explica_que_falta(activo):
    from django.core.management.base import CommandError

    with pytest.raises(CommandError, match="google_calendar_auth"):
        call_command("entrega_drive", stdout=StringIO())
