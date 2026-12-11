"""El radar aprende lo que Ulises le dice que no mire (apps/marketing/aprender.py)."""

from datetime import date

import pytest
from django.test import override_settings

from apps.marketing import aprender, radar, tendencias
from apps.marketing.models import CuentaReferencia, Ignorado, PostReferencia, Tendencia

pytestmark = pytest.mark.django_db


def _fila(shortcode, cuenta, tipo=Tendencia.Tipo.REEL, audio=""):
    return {"tipo": tipo, "fuente": "#diseno", "shortcode": shortcode, "url": f"https://x/{shortcode}",
            "cuenta": cuenta, "caption": "", "fecha": None, "likes": 10, "comentarios": 1, "vistas": 100,
            "puntaje": 5.0, "audio_id": audio, "cancion": "C", "artista": "A", "original": False}


def test_cuenta_ignorada_no_se_guarda_ni_suma_sonidos():
    aprender.ignorar("cuenta", "@Recetas", "No es de mi rubro", "#diseno")
    out = tendencias.guardar([_fila("a", "recetas", audio="1"), _fila("b", "estudio", audio="2")], date(2026, 12, 7))
    assert out["reels"] == 1 and out["sonidos"] == 1
    assert list(Tendencia.objects.exclude(tipo="sonido").values_list("cuenta", flat=True)) == ["estudio"]


def test_vigentes_excluye_cuentas_ignoradas_ya_guardadas():
    from django.utils import timezone

    semana = timezone.localdate()
    tendencias.guardar([_fila("a", "recetas"), _fila("b", "estudio")], semana)
    aprender.ignorar("cuenta", "recetas")
    assert [r["cuenta"] for r in tendencias.vigentes()["reels"]] == ["@estudio"]


@override_settings(TENDENCIAS_HASHTAGS="diseno, recetas, marketing")
def test_hashtag_ignorado_no_se_busca_mas():
    aprender.ignorar("hashtag", "#Recetas")
    assert tendencias.hashtags() == ["diseno", "marketing"]


def test_patron_de_hashtag_con_ruido():
    for c in ("a", "b"):
        aprender.ignorar("cuenta", c, fuente="#recetas")
    assert aprender.hashtags_con_ruido() == []
    aprender.ignorar("cuenta", "c", fuente="#recetas")
    assert aprender.hashtags_con_ruido() == [{"hashtag": "recetas", "cuentas": 3}]
    aprender.ignorar("hashtag", "recetas")
    assert aprender.hashtags_con_ruido() == []


def test_pausar_cuenta_la_saca_del_brief():
    from django.utils import timezone

    c = CuentaReferencia.objects.create(usuario="otra", ultima_lectura=timezone.now())
    PostReferencia.objects.create(cuenta=c, shortcode="s1", es_outlier=True, factor=3, fecha=timezone.now())
    assert len(radar.datos_brief()["outliers"]) == 1
    aprender.pausar_cuenta(c, "Nada que ver")
    c.refresh_from_db()
    assert not c.activa and "Nada que ver" in c.notas
    assert radar.datos_brief()["outliers"] == [] and c not in radar.cuentas_activas()
    aprender.reactivar_cuenta(c)
    assert c in radar.cuentas_activas()


def test_ignorar_vacio_falla_y_deshacer():
    with pytest.raises(ValueError):
        aprender.ignorar("cuenta", "@")
    obj = aprender.ignorar("cuenta", "x")
    aprender.dejar_de_ignorar(obj.pk)
    assert not Ignorado.objects.exists()
